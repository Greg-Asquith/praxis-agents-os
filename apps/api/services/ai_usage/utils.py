# apps/api/services/ai_usage/utils.py

"""Shared AI usage conversion, persistence, and aggregation mechanics."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic_ai.usage import RequestUsage
from sqlalchemy import Label, Numeric, cast, func
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.ai_usage_event import AIUsageEvent
from services.ai_usage.domain import (
    PURPOSE_IMAGE_GENERATION,
    PURPOSE_VIDEO_GENERATION,
    PURPOSE_VIDEO_TRANSCRIPTION,
    AIUsageEventData,
)
from services.ai_usage.pricing import (
    CONTEXT_TIER_LONG,
    CONTEXT_TIER_STANDARD,
    ImageTokenPrice,
    ModelPrice,
    find_audio_input_price,
    find_image_output_price,
    find_image_token_price,
    find_price,
    long_context_threshold,
)
from services.ai_usage.schemas import (
    BreakdownUsageRow,
    DailyUsagePoint,
    ModelUsageRow,
    PricingCoverage,
    TokenCounts,
    UsageSummaryResponse,
    UsageTotals,
)

_MILLION = Decimal(1_000_000)
_HUNDRED = Decimal(100)
# Ledger details that select a price, grouped on as `UsageBucket` fields.
_OUTPUT_PRICE_DETAIL_KEYS = (
    "image_model",
    "image_quality",
    "image_size",
    "processing",
    "context_tier",
    "region",
)
# OpenAI, Anthropic, and Gemini bill batch requests at half their standard token rates.
_BATCH_PRICE_FACTOR = Decimal("0.5")


@dataclass(frozen=True)
class UsageRange:
    from_: datetime
    to: datetime


@dataclass(frozen=True)
class UsageBucket:
    day: date
    provider: str
    model: str
    input_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    output_tokens: int
    requests: int
    invocations: int = 0
    purpose: str | None = None
    image_model: str | None = None
    image_quality: str | None = None
    image_size: str | None = None
    # "batch" for requests a provider batch API ran.
    processing: str | None = None
    # "long" for requests over the model's long-context threshold.
    context_tier: str | None = None
    # The serving region, for transports with regional rates.
    region: str | None = None
    audio_seconds: Decimal = Decimal(0)
    input_image_tokens: int = 0
    output_text_tokens: int = 0
    # What the provider reported charging, for providers that bill in their own units.
    billed_usd: Decimal = Decimal(0)
    key: str | None = None
    label: str | None = None

    @property
    def uncached_input_tokens(self) -> int:
        """Return the disjoint input subset after removing cached tokens."""
        return max(0, self.input_tokens - self.cache_read_tokens - self.cache_write_tokens)

    @property
    def tokens(self) -> int:
        return (
            self.uncached_input_tokens
            + self.cache_read_tokens
            + self.cache_write_tokens
            + self.output_tokens
        )


@dataclass
class UsageFold:
    tokens_by_class: TokenCounts = field(default_factory=TokenCounts)
    requests: int = 0
    estimated_cost_usd: Decimal = Decimal(0)
    priced_tokens: int = 0
    unpriced_tokens: int = 0
    priced_requests: int = 0
    unpriced_requests: int = 0
    has_priced_bucket: bool = False
    priced_image_generations: int = 0
    unpriced_image_generations: int = 0
    priced_video_generations: int = 0
    unpriced_video_generations: int = 0

    @property
    def tokens(self) -> int:
        return sum(
            (
                self.tokens_by_class.input,
                self.tokens_by_class.cache_read,
                self.tokens_by_class.cache_write,
                self.tokens_by_class.output,
            )
        )


def resolve_usage_range(
    from_: datetime | None,
    to: datetime | None,
    *,
    now: datetime | None = None,
) -> UsageRange:
    current = (now or datetime.now(UTC)).astimezone(UTC)
    end = to or current
    start = from_ or (end - timedelta(days=30))
    if start.tzinfo is None or end.tzinfo is None:
        raise AppValidationError("Usage range timestamps must include a UTC offset.")
    start = start.astimezone(UTC)
    end = end.astimezone(UTC)
    if start >= end:
        raise AppValidationError("Usage range start must be before its end.")
    if end - start > timedelta(days=92):
        raise AppValidationError("Usage range cannot exceed 92 days.")
    return UsageRange(from_=start, to=end)


def usage_range_days(usage_range: UsageRange) -> list[date]:
    """List every UTC calendar day touched by the half-open usage range."""
    first = usage_range.from_.date()
    last = (usage_range.to - timedelta(microseconds=1)).date()
    return [first + timedelta(days=offset) for offset in range((last - first).days + 1)]


def output_price_columns() -> list[Label]:
    """Returns the price-selecting details as labelled columns to select and group on."""
    return [AIUsageEvent.details[key].astext.label(key) for key in _OUTPUT_PRICE_DETAIL_KEYS]


def metered_quantity_columns() -> list[Label]:
    """Returns the summed seconds and image token modalities for one grouped bucket."""
    return [
        func.sum(cast(AIUsageEvent.details[key].astext, Numeric)).label(key)
        for key in (
            "audio_seconds",
            "input_image_tokens",
            "output_text_tokens",
            "billed_usd",
        )
    ]


def output_price_values(row: Any) -> dict[str, Any]:
    """Returns the `UsageBucket` price fields of a row selected with both helpers."""
    return {
        **{key: getattr(row, key) for key in _OUTPUT_PRICE_DETAIL_KEYS},
        "audio_seconds": Decimal(row.audio_seconds or 0),
        "input_image_tokens": int(row.input_image_tokens or 0),
        "output_text_tokens": int(row.output_text_tokens or 0),
        "billed_usd": Decimal(row.billed_usd or 0),
    }


def bucket_cost(bucket: UsageBucket, price: ModelPrice) -> Decimal:
    cost = (
        Decimal(bucket.uncached_input_tokens) * price.input_usd_per_mtok
        + Decimal(bucket.cache_read_tokens) * price.cache_read_usd_per_mtok
        + Decimal(bucket.cache_write_tokens) * price.cache_write_usd_per_mtok
        + Decimal(bucket.output_tokens) * price.output_usd_per_mtok
    ) / _MILLION
    return cost * _BATCH_PRICE_FACTOR if bucket.processing == "batch" else cost


def bucket_price(bucket: UsageBucket) -> ModelPrice | None:
    return find_price(
        bucket.provider,
        bucket.model,
        bucket.day,
        context_tier=bucket.context_tier,
        region=bucket.region,
    )


def image_token_cost(bucket: UsageBucket, price: ImageTokenPrice) -> Decimal:
    """Price image input above the text rate, and image output apart from text output."""
    image_input = min(bucket.input_image_tokens, bucket.input_tokens)
    text_output = min(bucket.output_text_tokens, bucket.output_tokens)
    return (
        Decimal(bucket.input_tokens - image_input) * price.text_input_usd_per_mtok
        + Decimal(image_input) * price.image_input_usd_per_mtok
        + Decimal(bucket.output_tokens - text_output) * price.image_output_usd_per_mtok
        + Decimal(text_output) * price.text_output_usd_per_mtok
    ) / _MILLION


def fold_buckets(
    buckets: Iterable[tuple[UsageBucket, ModelPrice | None]],
) -> UsageFold:
    folded = UsageFold()
    for bucket, price in buckets:
        folded.tokens_by_class.input += bucket.uncached_input_tokens
        folded.tokens_by_class.cache_read += bucket.cache_read_tokens
        folded.tokens_by_class.cache_write += bucket.cache_write_tokens
        folded.tokens_by_class.output += bucket.output_tokens
        folded.requests += bucket.requests
        # Speech-to-text models bill per minute of audio, not per token.
        audio_price = (
            find_audio_input_price(bucket.provider, bucket.model, bucket.day, region=bucket.region)
            if bucket.purpose == PURPOSE_VIDEO_TRANSCRIPTION
            else None
        )
        image_token_price = (
            find_image_token_price(bucket.provider, bucket.model, bucket.day, region=bucket.region)
            if bucket.purpose == PURPOSE_IMAGE_GENERATION
            else None
        )
        billed = bucket.billed_usd > 0
        if price is None and audio_price is None and image_token_price is None and not billed:
            folded.unpriced_tokens += bucket.tokens
            folded.unpriced_requests += bucket.requests
        else:
            folded.has_priced_bucket = True
            folded.priced_tokens += bucket.tokens
            folded.priced_requests += bucket.requests
            if price is not None:
                folded.estimated_cost_usd += bucket_cost(bucket, price)
            if audio_price is not None:
                folded.estimated_cost_usd += bucket.audio_seconds / 60 * audio_price.usd_per_minute
            if image_token_price is not None:
                folded.estimated_cost_usd += image_token_cost(bucket, image_token_price)
            folded.estimated_cost_usd += bucket.billed_usd
        if bucket.purpose == PURPOSE_VIDEO_GENERATION:
            _fold_video_output(folded, bucket, priced=price is not None or billed)
        if bucket.purpose == PURPOSE_IMAGE_GENERATION:
            _fold_image_output(folded, bucket, priced=image_token_price is not None or billed)
    return folded


def _fold_image_output(folded: UsageFold, bucket: UsageBucket, *, priced: bool) -> None:
    if priced:
        folded.priced_image_generations += bucket.invocations
        return
    image_price = (
        find_image_output_price(
            bucket.provider,
            bucket.image_model,
            bucket.image_quality,
            bucket.image_size,
            bucket.day,
            region=bucket.region,
        )
        if bucket.image_model and bucket.image_quality and bucket.image_size
        else None
    )
    if image_price is None:
        folded.unpriced_image_generations += bucket.invocations
        return
    folded.has_priced_bucket = True
    folded.priced_image_generations += bucket.invocations
    folded.estimated_cost_usd += Decimal(bucket.invocations) * image_price.usd_per_image


def _fold_video_output(folded: UsageFold, bucket: UsageBucket, *, priced: bool) -> None:
    # Video is priced by token or by the provider's reported charge; anything else has none.
    if priced:
        folded.priced_video_generations += bucket.invocations
    else:
        folded.unpriced_video_generations += bucket.invocations


def decimal_share(numerator: int | Decimal, denominator: int | Decimal) -> Decimal:
    if denominator == 0:
        return Decimal(0)
    return Decimal(numerator) / Decimal(denominator)


def optional_cost_share(cost: Decimal, total_cost: Decimal) -> Decimal | None:
    if total_cost == 0:
        return None
    return cost / total_cost


def pricing_coverage(folded: UsageFold) -> PricingCoverage:
    total_tokens = folded.priced_tokens + folded.unpriced_tokens
    total_requests = folded.priced_requests + folded.unpriced_requests
    return PricingCoverage(
        priced_tokens=folded.priced_tokens,
        unpriced_tokens=folded.unpriced_tokens,
        token_coverage_percent=decimal_share(folded.priced_tokens, total_tokens) * _HUNDRED,
        priced_requests=folded.priced_requests,
        unpriced_requests=folded.unpriced_requests,
        request_coverage_percent=decimal_share(folded.priced_requests, total_requests) * _HUNDRED,
        priced_image_generations=folded.priced_image_generations,
        unpriced_image_generations=folded.unpriced_image_generations,
        priced_video_generations=folded.priced_video_generations,
        unpriced_video_generations=folded.unpriced_video_generations,
    )


def build_usage_summary_response(
    buckets: list[UsageBucket],
    usage_range: UsageRange,
) -> UsageSummaryResponse:
    """Fold daily pricing buckets into the shared workspace/platform summary."""
    priced = [(bucket, bucket_price(bucket)) for bucket in buckets]
    total = fold_buckets(priced)
    daily_buckets: dict[object, list] = defaultdict(list)
    model_buckets: dict[tuple[str, str], list] = defaultdict(list)
    for bucket, price in priced:
        daily_buckets[bucket.day].append((bucket, price))
        model_buckets[(bucket.provider, bucket.model)].append((bucket, price))

    # One point per UTC day in the range so charts render quiet days as zero, not gaps.
    daily = []
    for bucket_day in usage_range_days(usage_range):
        folded = fold_buckets(daily_buckets.get(bucket_day, []))
        daily.append(
            DailyUsagePoint(
                date=bucket_day,
                estimated_cost_usd=folded.estimated_cost_usd,
                tokens=folded.tokens,
                requests=folded.requests,
            )
        )

    models = []
    for (provider, model), grouped_buckets in model_buckets.items():
        folded = fold_buckets(grouped_buckets)
        models.append(
            ModelUsageRow(
                provider=provider,
                model=model,
                estimated_cost_usd=(
                    folded.estimated_cost_usd if folded.has_priced_bucket else None
                ),
                tokens=folded.tokens,
                requests=folded.requests,
                token_share=decimal_share(folded.tokens, total.tokens),
                priced_cost_share=(
                    optional_cost_share(folded.estimated_cost_usd, total.estimated_cost_usd)
                    if folded.has_priced_bucket
                    else None
                ),
                pricing_coverage=pricing_coverage(folded),
            )
        )
    models.sort(
        key=lambda row: (
            row.estimated_cost_usd is not None,
            row.estimated_cost_usd or 0,
            row.tokens,
        ),
        reverse=True,
    )

    return UsageSummaryResponse(
        from_=usage_range.from_,
        to=usage_range.to,
        totals=UsageTotals(
            estimated_cost_usd=total.estimated_cost_usd,
            tokens_by_class=total.tokens_by_class,
            requests=total.requests,
        ),
        pricing_coverage=pricing_coverage(total),
        daily=daily,
        models=models,
    )


def build_usage_breakdown_rows(buckets: list[UsageBucket]) -> list[BreakdownUsageRow]:
    """Fold daily pricing buckets into shared workspace/platform breakdown rows."""
    priced = [(bucket, bucket_price(bucket)) for bucket in buckets]
    total = fold_buckets(priced)
    grouped: dict[tuple[str, str], list] = defaultdict(list)
    for bucket, price in priced:
        grouped[(bucket.key or "unattributed", bucket.label or "Unattributed")].append(
            (bucket, price)
        )

    rows = []
    for (row_key, row_label), grouped_buckets in grouped.items():
        folded = fold_buckets(grouped_buckets)
        rows.append(
            BreakdownUsageRow(
                key=row_key,
                label=row_label,
                estimated_cost_usd=(
                    folded.estimated_cost_usd if folded.has_priced_bucket else None
                ),
                tokens_by_class=folded.tokens_by_class,
                requests=folded.requests,
                token_share=decimal_share(folded.tokens, total.tokens),
                priced_cost_share=(
                    optional_cost_share(folded.estimated_cost_usd, total.estimated_cost_usd)
                    if folded.has_priced_bucket
                    else None
                ),
                pricing_coverage=pricing_coverage(folded),
            )
        )
    rows.sort(
        key=lambda row: (
            row.estimated_cost_usd is not None,
            row.estimated_cost_usd or 0,
            sum(row.tokens_by_class.model_dump().values()),
        ),
        reverse=True,
    )
    return rows


def usage_values(usage: Any) -> dict[str, int]:
    """Return the four token classes and request counts from Pydantic AI usage."""
    values: dict[str, int] = {}
    for name in (
        "input_tokens",
        "cache_read_tokens",
        "cache_write_tokens",
        "output_tokens",
        "requests",
        "unmeasured_requests",
    ):
        raw = getattr(usage, name, 0) or 0
        if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
            raise ValueError(f"AI usage {name} must be a non-negative integer")
        values[name] = raw
    return values


@dataclass(slots=True)
class LongContextTally:
    """Sums the responses whose prompt is over the model's long-context threshold.

    Tiers apply per request, so each response is classified as it arrives. A response's
    `input_tokens` includes its cached tokens, which count towards the threshold.
    """

    provider: str
    model: str
    threshold: int | None = field(init=False)
    totals: dict[str, int] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        self.threshold = long_context_threshold(self.provider, self.model, datetime.now(UTC).date())

    def tier(self, usage: RequestUsage) -> str:
        """Returns the context tier of one response."""
        if self.threshold is not None and usage.input_tokens > self.threshold:
            return CONTEXT_TIER_LONG
        return CONTEXT_TIER_STANDARD

    def add(self, usage: RequestUsage) -> None:
        if self.tier(usage) == CONTEXT_TIER_STANDARD:
            return
        for name in ("input_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens"):
            self.totals[name] = self.totals.get(name, 0) + getattr(usage, name)
        self.totals["requests"] = self.totals.get("requests", 0) + 1

    def split(self, totals: dict[str, int]) -> dict[str, dict[str, int]]:
        """Splits usage totals into the long tally, capped at the totals, and the standard rest."""
        long = {name: min(self.totals.get(name, 0), value) for name, value in totals.items()}
        return {
            CONTEXT_TIER_STANDARD: {name: value - long[name] for name, value in totals.items()},
            CONTEXT_TIER_LONG: long,
        }


def add_event(db: AsyncSession, event: AIUsageEventData) -> None:
    db.add(AIUsageEvent(**event.row_values()))
