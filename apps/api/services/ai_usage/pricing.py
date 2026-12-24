# apps/api/services/ai_usage/pricing.py

"""Effective-dated public API prices for metered models."""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Protocol


class _EffectivePrice(Protocol):
    @property
    def effective_from(self) -> date: ...


@dataclass(frozen=True)
class LongContextRates:
    """Rates for a request whose prompt is over `threshold` input tokens, cached tokens included."""

    threshold: int
    input_usd_per_mtok: Decimal
    cache_read_usd_per_mtok: Decimal
    cache_write_usd_per_mtok: Decimal
    output_usd_per_mtok: Decimal


@dataclass(frozen=True)
class ModelPrice:
    provider: str
    model: str
    effective_from: date
    input_usd_per_mtok: Decimal
    cache_read_usd_per_mtok: Decimal
    cache_write_usd_per_mtok: Decimal
    output_usd_per_mtok: Decimal
    long_context: LongContextRates | None = None


@dataclass(frozen=True)
class RegionalPremium:
    """A factor on every rate for requests served outside a provider's global endpoint."""

    provider: str
    effective_from: date
    factor: Decimal
    # Set when only models released on or after this date pay the premium.
    models_released_from: date | None = None


@dataclass(frozen=True)
class ImageOutputPrice:
    provider: str
    model: str
    effective_from: date
    quality: str
    size: str
    usd_per_image: Decimal


@dataclass(frozen=True)
class ImageTokenPrice:
    """Per-token rates for image models that bill text and image tokens separately."""

    provider: str
    model: str
    effective_from: date
    text_input_usd_per_mtok: Decimal
    image_input_usd_per_mtok: Decimal
    image_output_usd_per_mtok: Decimal
    # Zero where the provider's text output isn't billed.
    text_output_usd_per_mtok: Decimal = Decimal(0)


@dataclass(frozen=True)
class AudioInputPrice:
    provider: str
    model: str
    effective_from: date
    usd_per_minute: Decimal


def _price(
    provider: str,
    model: str,
    effective_from: date,
    input_rate: str,
    cache_read_rate: str,
    cache_write_rate: str,
    output_rate: str,
    long_context: LongContextRates | None = None,
) -> ModelPrice:
    return ModelPrice(
        provider=provider,
        model=model,
        effective_from=effective_from,
        input_usd_per_mtok=Decimal(input_rate),
        cache_read_usd_per_mtok=Decimal(cache_read_rate),
        cache_write_usd_per_mtok=Decimal(cache_write_rate),
        output_usd_per_mtok=Decimal(output_rate),
        long_context=long_context,
    )


def _long(
    threshold: int, input_rate: str, cache_read_rate: str, cache_write_rate: str, output_rate: str
) -> LongContextRates:
    return LongContextRates(
        threshold=threshold,
        input_usd_per_mtok=Decimal(input_rate),
        cache_read_usd_per_mtok=Decimal(cache_read_rate),
        cache_write_usd_per_mtok=Decimal(cache_write_rate),
        output_usd_per_mtok=Decimal(output_rate),
    )


# OpenAI's long-context tier doubles input, cached input, and cache writes, and raises output by half.
_OPENAI_LONG_CONTEXT_TOKENS = 272_000


def _openai_price(
    model: str,
    effective_from: date,
    input_rate: str,
    cache_read: str,
    cache_write: str,
    output: str,
) -> ModelPrice:
    return _price(
        "openai",
        model,
        effective_from,
        input_rate,
        cache_read,
        cache_write,
        output,
        LongContextRates(
            threshold=_OPENAI_LONG_CONTEXT_TOKENS,
            input_usd_per_mtok=Decimal(input_rate) * 2,
            cache_read_usd_per_mtok=Decimal(cache_read) * 2,
            cache_write_usd_per_mtok=Decimal(cache_write) * 2,
            output_usd_per_mtok=Decimal(output) * Decimal("1.5"),
        ),
    )


# Standard OpenAI API rates as of 2026-12-24. Prompts over 272K input tokens take the
# long-context rates; data residency hosts add `REGIONAL_PREMIUMS`.
# https://developers.openai.com/api/docs/pricing (long-context rates checked 2026-12-24)
_OPENAI_PRICES = (
    # https://developers.openai.com/api/docs/models/gpt-6.3-astra (2026-12-16).
    _openai_price("gpt-6.3-astra", date(2026, 12, 11), "8", "0.4", "10", "40"),
    _openai_price("gpt-6.2-astra", date(2026, 11, 17), "8", "0.4", "10", "40"),
    _openai_price("gpt-6.2-sol", date(2026, 11, 17), "2", "0.1", "2.5", "10"),
    # https://developers.openai.com/api/docs/models/gpt-6.1-terra (2026-11-05).
    _openai_price("gpt-6.1-terra", date(2026, 10, 26), "1", "0.05", "1.25", "5"),
    # https://developers.openai.com/api/docs/models/gpt-6.1-sol (2026-09-29).
    _openai_price("gpt-6.1-sol", date(2026, 9, 29), "2", "0.1", "2.5", "10"),
    # GPT-6 Sol and Luna model pages (2026-09-22), Standard processing.
    _openai_price("gpt-6-sol", date(2026, 9, 22), "2", "0.2", "2.5", "10"),
    _openai_price("gpt-6-luna", date(2026, 9, 22), "0.1", "0.01", "0.125", "0.5"),
    # https://developers.openai.com/api/docs/models/gpt-6-astra (2026-09-07).
    _openai_price("gpt-6-astra", date(2026, 9, 7), "10", "1", "12.5", "50"),
    _openai_price("gpt-5.6-sol", date(2026, 7, 9), "5", "0.5", "6.25", "30"),
    # Promotional rate ran through 30 November 2026; standard rates resumed on 1 December.
    _openai_price("gpt-5.6-sol", date(2026, 8, 21), "4", "0.4", "5", "20"),
    _openai_price("gpt-5.6-sol", date(2026, 12, 1), "5", "0.5", "6.25", "30"),
    _openai_price("gpt-5.6-terra", date(2026, 7, 9), "2.5", "0.25", "3.125", "15"),
    _openai_price("gpt-5.6-terra", date(2026, 7, 30), "2", "0.2", "2.5", "12"),
    _openai_price("gpt-5.6-luna", date(2026, 7, 9), "1", "0.1", "1.25", "6"),
    _openai_price("gpt-5.6-luna", date(2026, 7, 30), "0.2", "0.02", "0.25", "1.2"),
    _openai_price("gpt-5.5", date(2026, 4, 23), "5", "0.5", "5", "30"),
    _openai_price("gpt-5.4", date(2026, 3, 5), "2.5", "0.25", "2.5", "15"),
    _price("openai", "gpt-5.4-mini", date(2026, 3, 17), "0.75", "0.075", "0.75", "4.5"),
    _price("openai", "gpt-5.4-nano", date(2026, 3, 17), "0.2", "0.02", "0.2", "1.25"),
    _price("openai", "text-embedding-3-small", date(2024, 1, 25), "0.02", "0", "0", "0"),
    _price("openai", "text-embedding-3-large", date(2024, 1, 25), "0.13", "0", "0", "0"),
)

# Standard Claude API rates, shared by direct and global Vertex transports, as of
# 2026-12-24. Cache writes use the default five-minute rate; no call site asks for
# one-hour writes. Vertex regional endpoints add `REGIONAL_PREMIUMS`.
# https://platform.claude.com/docs/en/about-claude/pricing
_ANTHROPIC_PRICES = (
    # https://platform.claude.com/docs/en/models/fable-5-2/overview (2026-11-11).
    _price("anthropic", "claude-fable-5-2", date(2026, 11, 9), "8", "0.2", "10", "40"),
    _price("anthropic", "claude-opus-5-6", date(2026, 12, 21), "4", "0.2", "5", "20"),
    _price("anthropic", "claude-sonnet-5-6", date(2026, 12, 21), "2", "0.1", "2.5", "10"),
    # https://platform.claude.com/docs/en/about-claude/pricing (2026-09-29).
    _price("anthropic", "claude-opus-5-5", date(2026, 9, 22), "4", "0.2", "5", "20"),
    _price("anthropic", "claude-sonnet-5-5", date(2026, 9, 28), "2", "0.2", "2.5", "10"),
    # Cache reads cut to 0.05x input (release notes, 2026-10-07).
    _price("anthropic", "claude-sonnet-5-5", date(2026, 10, 7), "2", "0.1", "2.5", "10"),
    # Prompts over 100K tokens cost 5x, cache hits included. Checked 2026-11-30:
    # https://platform.claude.com/docs/en/about-claude/pricing
    _price(
        "anthropic",
        "claude-haiku-5-5",
        date(2026, 10, 7),
        "0.1",
        "0.01",
        "0.125",
        "0.5",
        _long(100_000, "0.5", "0.05", "0.625", "2.5"),
    ),
    _price("anthropic", "claude-fable-5-1", date(2026, 9, 1), "10", "0.25", "12.5", "50"),
    _price("anthropic", "claude-fable-5", date(2026, 6, 9), "10", "1", "12.5", "50"),
    _price("anthropic", "claude-opus-4-8", date(2026, 5, 27), "5", "0.5", "6.25", "25"),
    _price("anthropic", "claude-opus-4-7", date(2026, 5, 27), "5", "0.5", "6.25", "25"),
    _price("anthropic", "claude-opus-4-6", date(2026, 5, 27), "5", "0.5", "6.25", "25"),
    # Anthropic cancelled the 2026-09-01 increase; the launch rate is standard.
    _price("anthropic", "claude-sonnet-5", date(2026, 6, 30), "2", "0.2", "2.5", "10"),
    _price("anthropic", "claude-sonnet-4-6", date(2026, 5, 27), "3", "0.3", "3.75", "15"),
    _price("anthropic", "claude-haiku-4-5", date(2026, 5, 27), "1", "0.1", "1.25", "5"),
)

# Standard Gemini Developer API rates as of 2026-12-24. Context-cache storage
# duration and non-standard execution tiers are outside the ledger contract.
# https://ai.google.dev/gemini-api/docs/pricing
_GOOGLE_PRICES = (
    _price("google", "gemini-4-neon", date(2026, 11, 18), "3", "0.15", "0", "15"),
    # All Gemini 4 models charge 1.25x input for cache writes from 2027-01-12. Checked 2026-12-16:
    # https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing
    _price("google", "gemini-4-neon", date(2027, 1, 12), "3", "0.15", "3.75", "15"),
    # Carbon standard rates checked 2026-12-16; cache writes start 2027-01-12.
    # https://ai.google.dev/gemini-api/docs/pricing#gemini-4-carbon
    _price("google", "gemini-4-carbon", date(2026, 11, 10), "2", "0.1", "0", "10"),
    _price("google", "gemini-4-carbon", date(2026, 12, 1), "4", "0.2", "0", "20"),
    _price("google", "gemini-4-carbon", date(2027, 1, 12), "4", "0.2", "5", "20"),
    # Argon standard rates checked 2026-10-13; implicit caching has no write charge.
    # https://ai.google.dev/gemini-api/docs/pricing#gemini-4-argon
    _price("google", "gemini-4-argon", date(2026, 10, 13), "2", "0.1", "0", "10"),
    _price("google", "gemini-4-argon", date(2026, 12, 1), "4", "0.2", "0", "20"),
    # Hydrogen standard rates checked 2026-11-13; implicit caching has no write charge.
    # https://ai.google.dev/gemini-api/docs/pricing#gemini-4-hydrogen
    _price("google", "gemini-4-hydrogen", date(2026, 11, 12), "1.5", "0.075", "0", "7.5"),
    _price("google", "gemini-4-hydrogen", date(2027, 1, 12), "1.5", "0.075", "1.875", "7.5"),
    # Helium standard rates checked 2026-12-18; Vertex `global` matches.
    # https://ai.google.dev/gemini-api/docs/pricing#gemini-helium
    _price("google", "gemini-helium", date(2026, 12, 18), "1.5", "0.075", "0", "7.5"),
    _price("google", "gemini-helium", date(2027, 1, 12), "1.5", "0.075", "1.875", "7.5"),
    # Checked 2026-12-18: input only, as Decisions writes no output and has no caching.
    # https://ai.google.dev/gemini-api/docs/pricing#gemini-decision
    _price("google", "gemini-decision-1", date(2026, 11, 11), "0.1", "0", "0", "0"),
    _price("google", "gemini-decision-2", date(2026, 12, 15), "0.1", "0", "0", "0"),
    _price("google", "gemini-3.8-flash", date(2026, 9, 2), "0.75", "0.075", "0.75", "3.75"),
    _price("google", "gemini-3.8-flash", date(2027, 1, 1), "1.5", "0.15", "1.5", "7.5"),
    _price("google", "gemini-3.7-flash", date(2026, 8, 13), "0.75", "0.075", "0.75", "3.75"),
    _price("google", "gemini-3.7-flash", date(2027, 1, 1), "1.5", "0.15", "1.5", "7.5"),
    _price("google", "gemini-3.6-flash", date(2026, 8, 12), "1.5", "0.15", "1.5", "7.5"),
    _price("google", "gemini-3.6-flash", date(2026, 8, 13), "0.75", "0.075", "0.75", "3.75"),
    _price("google", "gemini-3.6-flash", date(2027, 1, 1), "1.5", "0.15", "1.5", "7.5"),
    _price("google", "gemini-3.5-flash", date(2026, 7, 21), "1.5", "0.15", "1.5", "9"),
    _price("google", "gemini-3.5-flash-lite", date(2026, 8, 12), "0.3", "0.03", "0.3", "2.5"),
    # Prompts over 200K tokens take the long-context rates. Checked 2026-11-30:
    # https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing
    _price(
        "google",
        "gemini-3.1-pro",
        date(2026, 8, 12),
        "2",
        "0.2",
        "2",
        "12",
        _long(200_000, "4", "0.4", "4", "18"),
    ),
    _price("google", "gemini-3.1-flash-lite", date(2026, 8, 12), "0.25", "0.025", "0.25", "1.5"),
    _price("google", "gemini-embedding-2", date(2026, 4, 22), "0.2", "0", "0", "0"),
    # Video output is $12 a million and thinking $9; output is priced at the video rate.
    # No caching is listed. Checked 2026-11-17: https://ai.google.dev/gemini-api/docs/pricing
    _price("google", "gemini-omni-1.2-flash", date(2026, 11, 17), "1.5", "1.5", "0", "12"),
)

# Local Ollama inference has no provider API token charge. Operator-owned
# hardware and electricity are intentionally outside this token-price estimate.
# https://www.ollama.com/pricing (local models are unlimited on local hardware)
_OLLAMA_PRICES = (_price("ollama", "bge-m3", date(2024, 1, 1), "0", "0", "0", "0"),)

# Vertex public rates checked 2026-12-24. Prompts over 200K tokens double every rate.
# Cache writes use the input rate, as Vertex lists none.
# https://cloud.google.com/model-garden/partner-models/pricing
_GROK_LONG_CONTEXT = _long(200_000, "2.5", "0.4", "2.5", "5")
_XAI_PRICES = (
    _price(
        "xai",
        "grok-4-7",
        date(2026, 9, 30),
        "2",
        "0.5",
        "2",
        "6",
        _long(200_000, "4", "1", "4", "12"),
    ),
    _price(
        "xai",
        "grok-4-20-reasoning",
        date(2026, 9, 5),
        "1.25",
        "0.2",
        "1.25",
        "2.5",
        _GROK_LONG_CONTEXT,
    ),
    _price(
        "xai",
        "grok-4-20-non-reasoning",
        date(2026, 9, 5),
        "1.25",
        "0.2",
        "1.25",
        "2.5",
        _GROK_LONG_CONTEXT,
    ),
)

# Vertex public rates checked 2026-09-07; cache rates fall back to input pricing.
# https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing
_MISTRAL_PRICES = (
    _price("mistral", "mistral-small-2503", date(2026, 9, 7), "0.10", "0.10", "0.10", "0.30"),
)

_META_PRICES = (
    # Meta Model API list rates, checked 2026-12-16 (https://dev.meta.ai/docs/models).
    _price("meta", "muse-wonder-1.0", date(2026, 12, 16), "4", "0.2", "4", "20"),
    _price("meta", "muse-spark-1.3", date(2026, 12, 16), "1.25", "0.15", "1.25", "4.25"),
    _price("meta", "llama-4-maverick", date(2026, 9, 7), "0.35", "0.35", "0.35", "1.15"),
    _price("meta", "llama-4-scout", date(2026, 9, 7), "0.25", "0.25", "0.25", "0.70"),
    # Meta and Vertex list the same rates, checked 2026-12-18. No long-prompt premium.
    # https://cloud.google.com/model-garden/partner-models/pricing
    _price("meta", "muse-ember-1.1", date(2026, 12, 8), "0.07", "0.002", "0.07", "0.35"),
)

MODEL_PRICES: tuple[ModelPrice, ...] = (
    *_OPENAI_PRICES,
    *_ANTHROPIC_PRICES,
    *_GOOGLE_PRICES,
    *_OLLAMA_PRICES,
    *_XAI_PRICES,
    *_META_PRICES,
    *_MISTRAL_PRICES,
)

# The region a request's row records, for transports that serve more than one.
GLOBAL_REGION = "global"
CONTEXT_TIER_STANDARD = "standard"
CONTEXT_TIER_LONG = "long"

# Vertex `us`, `eu`, and single-region endpoints add 10% to every rate, in both context
# tiers. Vertex partner models have one price list. OpenAI data residency hosts add 10%
# "for models released on or after March 5, 2026", text, image, audio, and embedding alike;
# a model's first row in these tables is its release.
# Checked 2026-11-30: https://platform.claude.com/docs/en/about-claude/pricing,
# https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing, and
# https://developers.openai.com/api/docs/pricing
REGIONAL_PREMIUMS: tuple[RegionalPremium, ...] = (
    RegionalPremium("anthropic", date(2026, 1, 1), Decimal("1.1")),
    RegionalPremium("google", date(2026, 7, 1), Decimal("1.1")),
    RegionalPremium("openai", date(2026, 1, 1), Decimal("1.1"), date(2026, 3, 5)),
)

# Image-output estimates as of 2026-08-12. Text and source-image input costs are
# not included where the helper does not expose their image-model usage
# separately from its mainline model usage.
# https://developers.openai.com/api/docs/guides/image-generation#calculating-costs
_OPENAI_IMAGE_OUTPUT_PRICES = tuple(
    ImageOutputPrice("openai", "gpt-image-2", date(2026, 4, 21), quality, size, Decimal(cost))
    for quality, costs in {
        "low": {"1024x1024": "0.006", "1024x1536": "0.005", "1536x1024": "0.005"},
        "medium": {"1024x1024": "0.053", "1024x1536": "0.041", "1536x1024": "0.041"},
        "high": {"1024x1024": "0.211", "1024x1536": "0.165", "1536x1024": "0.165"},
    }.items()
    for size, cost in costs.items()
)

# Google image standard-tier output pricing. The native helper does
# not expose a resolution selector and Google documents 1K as the default.
# https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-image
_GOOGLE_IMAGE_OUTPUT_PRICES = (
    # https://ai.google.dev/gemini-api/docs/pricing#gemini-nano-banana-2.1
    ImageOutputPrice(
        "google",
        "gemini-nano-banana-2.1",
        date(2026, 10, 6),
        "standard",
        "1k",
        Decimal("0.0336"),
    ),
    ImageOutputPrice(
        "google",
        "gemini-3.1-flash-image",
        date(2026, 2, 26),
        "standard",
        "1k",
        Decimal("0.067"),
    ),
)

IMAGE_OUTPUT_PRICES: tuple[ImageOutputPrice, ...] = (
    *_OPENAI_IMAGE_OUTPUT_PRICES,
    *_GOOGLE_IMAGE_OUTPUT_PRICES,
)

# The direct Images API bills text and image tokens separately and reports no cache hits.
# https://developers.openai.com/api/docs/pricing#image-generation
IMAGE_TOKEN_PRICES: tuple[ImageTokenPrice, ...] = (
    *(
        ImageTokenPrice("openai", model, released, Decimal(5), Decimal(8), Decimal(30))
        for model, released in (
            ("gpt-image-2.5-flare", date(2026, 9, 8)),
            ("gpt-image-2.5-sunburst", date(2026, 9, 8)),
            ("gpt-image-2.6-flare", date(2026, 11, 4)),
            ("gpt-image-2.6-sunburst", date(2026, 11, 4)),
        )
    ),
    # Standard tier, checked 2026-12-08: input, image output, then text and thinking output.
    # https://ai.google.dev/gemini-api/docs/pricing#gemini-nano-banana-3
    ImageTokenPrice(
        "google",
        "gemini-nano-banana-3",
        date(2026, 12, 8),
        Decimal("1.5"),
        Decimal("1.5"),
        Decimal(30),
        Decimal("7.5"),
    ),
)


# Speech-to-text bills per minute of audio. Chirp 3 uses the standard tier, before volume discounts.
# https://cloud.google.com/speech-to-text/pricing and https://openai.com/api/pricing
AUDIO_INPUT_PRICES: tuple[AudioInputPrice, ...] = (
    AudioInputPrice("google", "chirp_3", date(2026, 10, 13), Decimal("0.016")),
    # Released 2023-03-01 at this rate, before OpenAI's data residency premium applies.
    AudioInputPrice("openai", "whisper-1", date(2023, 3, 1), Decimal("0.006")),
)


def _latest_effective[P: _EffectivePrice](
    prices: Iterable[P], on_date: date, **fields: object
) -> P | None:
    """Returns the latest price effective on a UTC usage date whose fields all match."""
    applicable = (
        price
        for price in prices
        if price.effective_from <= on_date
        and all(getattr(price, name) == value for name, value in fields.items())
    )
    return max(applicable, key=lambda price: price.effective_from, default=None)


def find_price(
    provider: str,
    model: str,
    on_date: date,
    *,
    context_tier: str | None = None,
    region: str | None = None,
) -> ModelPrice | None:
    """Return the latest price effective on a UTC usage date, for one context tier and region.

    Rows without a tier or a region price at the standard global rates.
    """
    price = _latest_effective(MODEL_PRICES, on_date, provider=provider, model=model)
    if price is None:
        return None
    if context_tier == CONTEXT_TIER_LONG and price.long_context is not None:
        long = price.long_context
        price = replace(
            price,
            input_usd_per_mtok=long.input_usd_per_mtok,
            cache_read_usd_per_mtok=long.cache_read_usd_per_mtok,
            cache_write_usd_per_mtok=long.cache_write_usd_per_mtok,
            output_usd_per_mtok=long.output_usd_per_mtok,
        )
    factor = regional_factor(provider, model, on_date, region)
    if factor == 1:
        return price
    return replace(
        price,
        input_usd_per_mtok=price.input_usd_per_mtok * factor,
        cache_read_usd_per_mtok=price.cache_read_usd_per_mtok * factor,
        cache_write_usd_per_mtok=price.cache_write_usd_per_mtok * factor,
        output_usd_per_mtok=price.output_usd_per_mtok * factor,
    )


def regional_factor(provider: str, model: str, on_date: date, region: str | None) -> Decimal:
    """Returns the factor on a model's rates for a request served in `region`."""
    premium = (
        _latest_effective(REGIONAL_PREMIUMS, on_date, provider=provider)
        if region and region != GLOBAL_REGION
        else None
    )
    if premium is None:
        return Decimal(1)
    if premium.models_released_from is not None:
        released = min(
            (
                price.effective_from
                for table in (
                    MODEL_PRICES,
                    IMAGE_OUTPUT_PRICES,
                    IMAGE_TOKEN_PRICES,
                    AUDIO_INPUT_PRICES,
                )
                for price in table
                if price.provider == provider and price.model == model
            ),
            default=None,
        )
        if released is None or released < premium.models_released_from:
            return Decimal(1)
    return premium.factor


def long_context_threshold(provider: str, model: str, on_date: date) -> int | None:
    """Returns the prompt size over which a request takes the model's long-context rates."""
    price = find_price(provider, model, on_date)
    return price.long_context.threshold if price and price.long_context else None


def find_image_output_price(
    provider: str,
    model: str,
    quality: str,
    size: str,
    on_date: date,
    *,
    region: str | None = None,
) -> ImageOutputPrice | None:
    """Return the latest exact image-output estimate for known output metadata."""
    price = _latest_effective(
        IMAGE_OUTPUT_PRICES, on_date, provider=provider, model=model, quality=quality, size=size
    )
    if price is None:
        return None
    factor = regional_factor(provider, model, on_date, region)
    return replace(price, usd_per_image=price.usd_per_image * factor)


def find_image_token_price(
    provider: str, model: str, on_date: date, *, region: str | None = None
) -> ImageTokenPrice | None:
    """Return the latest per-token image rates effective on a UTC usage date."""
    price = _latest_effective(IMAGE_TOKEN_PRICES, on_date, provider=provider, model=model)
    if price is None:
        return None
    factor = regional_factor(provider, model, on_date, region)
    return replace(
        price,
        text_input_usd_per_mtok=price.text_input_usd_per_mtok * factor,
        image_input_usd_per_mtok=price.image_input_usd_per_mtok * factor,
        image_output_usd_per_mtok=price.image_output_usd_per_mtok * factor,
        text_output_usd_per_mtok=price.text_output_usd_per_mtok * factor,
    )


def find_audio_input_price(
    provider: str, model: str, on_date: date, *, region: str | None = None
) -> AudioInputPrice | None:
    """Return the latest per-minute estimate for a speech-to-text model."""
    price = _latest_effective(AUDIO_INPUT_PRICES, on_date, provider=provider, model=model)
    if price is None:
        return None
    factor = regional_factor(provider, model, on_date, region)
    return replace(price, usd_per_minute=price.usd_per_minute * factor)
