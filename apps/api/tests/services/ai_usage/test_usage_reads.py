# apps/api/tests/services/ai_usage/test_usage_reads.py

"""Workspace usage aggregation and exact pricing tests."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.agent import Agent
from models.ai_usage_event import AIUsageEvent
from services.ai_usage.get_usage_breakdown import get_usage_breakdown
from services.ai_usage.get_usage_summary import get_usage_summary
from services.ai_usage.schemas import UsageDimension
from services.ai_usage.utils import resolve_usage_range
from tests.factories import build_user, build_workspace


def _event(workspace_id, occurred_at, **overrides) -> AIUsageEvent:
    values = {
        "workspace_id": workspace_id,
        "occurred_at": occurred_at,
        "provider": "anthropic",
        "model": "claude-sonnet-5",
        "purpose": "agent_run",
        "input_tokens": 1_000_000,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "output_tokens": 0,
        "requests": 1,
    }
    values.update(overrides)
    return AIUsageEvent(**values)


@pytest.mark.asyncio
async def test_summary_prices_utc_days_before_folding_and_sums_requests(
    db_session: AsyncSession,
) -> None:
    workspace = build_workspace(slug=f"usage-{uuid4().hex}")
    db_session.add(workspace)
    await db_session.flush()
    db_session.add_all(
        [
            _event(
                workspace.id,
                datetime(2026, 11, 30, 23, 59, tzinfo=UTC),
                provider="google",
                model="gemini-4-argon",
                cache_read_tokens=500_000,
                output_tokens=100_000,
                requests=3,
            ),
            _event(
                workspace.id,
                datetime(2026, 12, 1, 0, 0, tzinfo=UTC),
                provider="google",
                model="gemini-4-argon",
                cache_read_tokens=500_000,
                output_tokens=100_000,
                requests=2,
            ),
        ]
    )
    await db_session.flush()

    summary = await get_usage_summary(
        db_session,
        workspace_id=workspace.id,
        from_=datetime(2026, 11, 30, tzinfo=UTC),
        to=datetime(2026, 12, 2, tzinfo=UTC),
    )

    assert summary.totals.estimated_cost_usd == Decimal("6.15")
    assert summary.totals.requests == 5
    assert [point.estimated_cost_usd for point in summary.daily] == [
        Decimal("2.05"),
        Decimal("4.10"),
    ]


@pytest.mark.asyncio
async def test_summary_prices_tier_region_and_batch_rows(db_session: AsyncSession) -> None:
    occurred_at = datetime(2026, 11, 20, 12, tzinfo=UTC)
    long_on_eu = {"context_tier": "long", "region": "eu"}
    costs = []
    for details in (
        None,
        {"processing": "batch"},
        long_on_eu,
        {**long_on_eu, "processing": "batch"},
    ):
        workspace = build_workspace(slug=f"tiers-{uuid4().hex}")
        db_session.add(workspace)
        await db_session.flush()
        db_session.add(
            _event(
                workspace.id,
                occurred_at,
                model="claude-haiku-5-5",
                output_tokens=200_000,
                details=details,
            )
        )
        await db_session.flush()
        summary = await get_usage_summary(
            db_session,
            workspace_id=workspace.id,
            from_=datetime(2026, 11, 20, tzinfo=UTC),
            to=datetime(2026, 11, 21, tzinfo=UTC),
        )
        costs.append(summary.totals.estimated_cost_usd)

    standard, batch, long_eu, long_eu_batch = costs
    assert standard == Decimal("0.2")
    assert batch == standard / 2
    # Haiku 5.5's long-context rates are 5x, and Vertex `eu` adds 10%.
    assert long_eu == standard * Decimal("5.5")
    assert long_eu_batch == long_eu / 2


@pytest.mark.asyncio
async def test_summary_zero_fills_every_utc_day_in_range(db_session: AsyncSession) -> None:
    workspace = build_workspace(slug=f"gaps-{uuid4().hex}")
    db_session.add(workspace)
    await db_session.flush()
    db_session.add_all(
        [
            _event(workspace.id, datetime(2026, 8, 12, 12, tzinfo=UTC), requests=1),
            _event(workspace.id, datetime(2026, 8, 15, 12, tzinfo=UTC), requests=2),
        ]
    )
    await db_session.flush()

    summary = await get_usage_summary(
        db_session,
        workspace_id=workspace.id,
        from_=datetime(2026, 8, 11, 9, 30, tzinfo=UTC),
        to=datetime(2026, 8, 16, 9, 30, tzinfo=UTC),
    )

    assert [str(point.date) for point in summary.daily] == [
        "2026-08-11",
        "2026-08-12",
        "2026-08-13",
        "2026-08-14",
        "2026-08-15",
        "2026-08-16",
    ]
    assert [point.requests for point in summary.daily] == [0, 1, 0, 0, 2, 0]
    assert [point.estimated_cost_usd for point in summary.daily] == [
        Decimal("0"),
        Decimal("2"),
        Decimal("0"),
        Decimal("0"),
        Decimal("2"),
        Decimal("0"),
    ]
    assert summary.totals.requests == 3


@pytest.mark.asyncio
async def test_summary_uses_half_open_range_and_exposes_unpriced_coverage(
    db_session: AsyncSession,
) -> None:
    workspace = build_workspace(slug=f"coverage-{uuid4().hex}")
    db_session.add(workspace)
    await db_session.flush()
    db_session.add_all(
        [
            _event(
                workspace.id,
                datetime(2026, 8, 12, 12, tzinfo=UTC),
                input_tokens=1,
                output_tokens=1,
                requests=4,
            ),
            _event(
                workspace.id,
                datetime(2026, 8, 12, 13, tzinfo=UTC),
                provider="azure",
                model="customer-deployment",
                input_tokens=2,
                output_tokens=0,
                requests=7,
            ),
            _event(
                workspace.id,
                datetime(2026, 8, 13, tzinfo=UTC),
                input_tokens=9_000_000,
                requests=99,
            ),
        ]
    )
    await db_session.flush()

    summary = await get_usage_summary(
        db_session,
        workspace_id=workspace.id,
        from_=datetime(2026, 8, 12, tzinfo=UTC),
        to=datetime(2026, 8, 13, tzinfo=UTC),
    )

    assert summary.totals.estimated_cost_usd == Decimal("0.000012")
    assert summary.totals.requests == 11
    assert summary.pricing_coverage.priced_tokens == 2
    assert summary.pricing_coverage.unpriced_tokens == 2
    assert summary.pricing_coverage.priced_requests == 4
    assert summary.pricing_coverage.unpriced_requests == 7
    unpriced = next(row for row in summary.models if row.provider == "azure")
    assert unpriced.estimated_cost_usd is None
    assert unpriced.priced_cost_share is None


@pytest.mark.asyncio
async def test_summary_reconciles_inclusive_cached_input_with_provider_cost(
    db_session: AsyncSession,
) -> None:
    workspace = build_workspace(slug=f"inclusive-input-{uuid4().hex}")
    db_session.add(workspace)
    await db_session.flush()
    occurred_at = datetime(2026, 8, 13, 12, tzinfo=UTC)
    db_session.add_all(
        [
            _event(
                workspace.id,
                occurred_at,
                provider="openai",
                model="gpt-5.6-luna",
                input_tokens=521_813,
                cache_read_tokens=395_052,
                cache_write_tokens=126_020,
                output_tokens=12_051,
                requests=29,
            ),
            _event(
                workspace.id,
                occurred_at,
                provider="openai",
                model="text-embedding-3-small",
                purpose="embedding_kb_search",
                input_tokens=78,
                requests=5,
            ),
        ]
    )
    await db_session.flush()

    summary = await get_usage_summary(
        db_session,
        workspace_id=workspace.id,
        from_=datetime(2026, 8, 13, tzinfo=UTC),
        to=datetime(2026, 8, 14, tzinfo=UTC),
    )

    assert summary.totals.estimated_cost_usd == Decimal("0.054017")
    assert summary.totals.tokens_by_class.model_dump() == {
        "input": 819,
        "cache_read": 395_052,
        "cache_write": 126_020,
        "output": 12_051,
    }
    assert summary.pricing_coverage.priced_tokens == 533_942


@pytest.mark.asyncio
async def test_summary_adds_image_output_cost_and_exposes_incomplete_metadata(
    db_session: AsyncSession,
) -> None:
    workspace = build_workspace(slug=f"image-cost-{uuid4().hex}")
    db_session.add(workspace)
    await db_session.flush()
    occurred_at = datetime(2026, 10, 12, 12, tzinfo=UTC)
    db_session.add_all(
        [
            _event(
                workspace.id,
                occurred_at,
                purpose="image_generation",
                provider="openai",
                model="gpt-5.6-luna",
                input_tokens=1,
                details={
                    "action": "generate",
                    "image_model": "gpt-image-2",
                    "image_quality": "medium",
                    "image_size": "1024x1024",
                },
            ),
            _event(
                workspace.id,
                occurred_at,
                purpose="image_generation",
                provider="openai",
                model="gpt-5.6-luna",
                input_tokens=1,
                details={"action": "generate", "image_model": "gpt-image-2"},
            ),
            _event(
                workspace.id,
                occurred_at,
                purpose="image_generation",
                provider="google",
                model="gemini-nano-banana-2.1",
                input_tokens=10,
                output_tokens=1120,
                details={
                    "action": "generate",
                    "image_model": "gemini-nano-banana-2.1",
                    "image_quality": "standard",
                    "image_size": "1k",
                },
            ),
        ]
    )
    await db_session.flush()

    summary = await get_usage_summary(
        db_session,
        workspace_id=workspace.id,
        from_=datetime(2026, 10, 12, tzinfo=UTC),
        to=datetime(2026, 10, 13, tzinfo=UTC),
    )

    assert summary.totals.estimated_cost_usd == Decimal("0.0866004")
    assert summary.pricing_coverage.priced_image_generations == 2
    assert summary.pricing_coverage.unpriced_image_generations == 1


@pytest.mark.asyncio
async def test_summary_prices_token_billed_video_by_its_tokens(db_session: AsyncSession) -> None:
    workspace = build_workspace(slug=f"omni-cost-{uuid4().hex}")
    db_session.add(workspace)
    await db_session.flush()
    db_session.add(
        _event(
            workspace.id,
            datetime(2026, 11, 17, 12, tzinfo=UTC),
            purpose="video_generation",
            provider="google",
            model="gemini-omni-1.2-flash",
            input_tokens=38,
            output_tokens=23_168,
            details={"media_model": "omni-1.2-flash"},
        )
    )
    await db_session.flush()

    summary = await get_usage_summary(
        db_session,
        workspace_id=workspace.id,
        from_=datetime(2026, 11, 17, tzinfo=UTC),
        to=datetime(2026, 11, 18, tzinfo=UTC),
    )

    # Omni has no per-second rate; its tokens price it and it isn't an incomplete output.
    assert summary.totals.estimated_cost_usd == Decimal("0.278073")
    assert summary.pricing_coverage.priced_video_generations == 1
    assert summary.pricing_coverage.unpriced_video_generations == 0


async def test_summary_prices_transcription_per_audio_minute_or_by_tokens(
    db_session: AsyncSession,
) -> None:
    workspace = build_workspace(slug=f"transcription-cost-{uuid4().hex}")
    db_session.add(workspace)
    await db_session.flush()
    occurred_at = datetime(2026, 10, 13, 12, tzinfo=UTC)

    def transcription(provider: str, model: str, seconds: int, **tokens) -> AIUsageEvent:
        return _event(
            workspace.id,
            occurred_at,
            purpose="video_transcription",
            provider=provider,
            model=model,
            input_tokens=tokens.get("input_tokens", 0),
            details={"audio_seconds": seconds, "chunks": 1},
        )

    db_session.add_all(
        [
            transcription("google", "chirp_3", 90),
            transcription("google", "chirp_3", 30),
            transcription("openai", "whisper-1", 300),
            transcription("google", "gemini-3.8-flash", 600, input_tokens=1_000_000),
        ]
    )
    await db_session.flush()

    summary = await get_usage_summary(
        db_session,
        workspace_id=workspace.id,
        from_=datetime(2026, 10, 13, tzinfo=UTC),
        to=datetime(2026, 10, 14, tzinfo=UTC),
    )

    # 2 minutes of Chirp 3 ($0.016), 5 of whisper-1 ($0.006), and Gemini's tokens alone.
    assert summary.totals.estimated_cost_usd == Decimal("0.812")
    assert summary.pricing_coverage.unpriced_requests == 0


@pytest.mark.parametrize("direct", [False, True])
async def test_summary_prices_direct_2_5_images_by_token_modality(
    db_session: AsyncSession, direct: bool
) -> None:
    action, image_model = "generate", "gpt-image-2.5-flare"
    workspace = build_workspace(slug=f"image-25-cost-{uuid4().hex}")
    db_session.add(workspace)
    await db_session.flush()
    occurred_at = datetime(2026, 9, 9, 12, tzinfo=UTC)
    db_session.add_all(
        [
            _event(
                workspace.id,
                occurred_at,
                purpose="image_generation",
                provider="openai",
                model=image_model if direct else "gpt-5.6-luna",
                input_tokens=10,
                output_tokens=2,
                details={
                    "action": action,
                    "image_model": image_model,
                    "input_image_tokens": 4,
                    "output_text_tokens": 1,
                    **metadata,
                },
            )
            for metadata in ({"image_quality": "medium", "image_size": "1024x1024"}, {})
        ]
    )
    await db_session.flush()

    summary = await get_usage_summary(
        db_session,
        workspace_id=workspace.id,
        from_=datetime(2026, 9, 9, tzinfo=UTC),
        to=datetime(2026, 9, 10, tzinfo=UTC),
    )

    # Per direct row: 6 text input at $5, 4 image input at $8, 1 image output at $30 per
    # million, with the text output unbilled. Historical helper rows keep Luna's rates.
    assert summary.totals.estimated_cost_usd == (
        Decimal("0.000184") if direct else Decimal("0.0000088")
    )
    assert summary.pricing_coverage.priced_tokens == 24
    assert summary.pricing_coverage.unpriced_tokens == 0
    assert summary.models[0].model == (image_model if direct else "gpt-5.6-luna")
    assert summary.pricing_coverage.priced_image_generations == (2 if direct else 0)
    assert summary.pricing_coverage.unpriced_image_generations == (0 if direct else 2)


@pytest.mark.asyncio
async def test_summary_prices_nano_banana_3_images_and_thinking_at_their_own_rates(
    db_session: AsyncSession,
) -> None:
    workspace = build_workspace(slug=f"image-nb3-cost-{uuid4().hex}")
    db_session.add(workspace)
    await db_session.flush()
    db_session.add(
        _event(
            workspace.id,
            datetime(2026, 12, 8, 12, tzinfo=UTC),
            purpose="image_generation",
            provider="google",
            model="gemini-nano-banana-3",
            input_tokens=1000,
            output_tokens=1980,
            details={
                "action": "generate",
                "image_model": "gemini-nano-banana-3",
                "image_size": "2k",
                "output_text_tokens": 300,
            },
        )
    )
    await db_session.flush()

    summary = await get_usage_summary(
        db_session,
        workspace_id=workspace.id,
        from_=datetime(2026, 12, 8, tzinfo=UTC),
        to=datetime(2026, 12, 9, tzinfo=UTC),
    )

    # 1,000 input at $1.50, a 2K image's 1,680 tokens at $30, and 300 thinking at $7.50.
    assert summary.totals.estimated_cost_usd == Decimal("0.05415")
    assert summary.pricing_coverage.priced_image_generations == 1


@pytest.mark.asyncio
async def test_summary_prices_provider_billed_images_by_the_reported_charge(
    db_session: AsyncSession,
) -> None:
    workspace = build_workspace(slug=f"runway-cost-{uuid4().hex}")
    db_session.add(workspace)
    await db_session.flush()
    occurred_at = datetime(2026, 11, 30, 12, tzinfo=UTC)
    db_session.add_all(
        [
            _event(
                workspace.id,
                occurred_at,
                purpose="image_generation",
                provider="runway",
                model="seedream5.5",
                input_tokens=0,
                details={"image_model": "seedream5.5", **charge},
            )
            # A refused task Runway still charged, and a success with two references.
            for charge in ({"billed_usd": "0.02"}, {"billed_usd": "0.028"})
        ]
    )
    await db_session.flush()

    summary = await get_usage_summary(
        db_session,
        workspace_id=workspace.id,
        from_=datetime(2026, 11, 30, tzinfo=UTC),
        to=datetime(2026, 12, 1, tzinfo=UTC),
    )

    assert summary.totals.estimated_cost_usd == Decimal("0.048")
    assert summary.pricing_coverage.priced_image_generations == 2
    assert summary.pricing_coverage.unpriced_image_generations == 0


@pytest.mark.asyncio
async def test_breakdown_labels_soft_deleted_and_unattributed_entities(
    db_session: AsyncSession,
) -> None:
    owner = build_user(email=f"usage-owner-{uuid4().hex}@example.com")
    workspace = build_workspace(slug=f"labels-{uuid4().hex}")
    db_session.add_all([owner, workspace])
    await db_session.flush()
    agent = Agent(
        id=uuid4(),
        name="Former agent",
        slug=f"former-{uuid4().hex}",
        instructions="Test",
        workspace_id=workspace.id,
        created_by=owner.id,
        deleted=True,
    )
    removed_user = build_user(email=f"removed-{uuid4().hex}@example.com")
    removed_user.deleted = True
    db_session.add_all([agent, removed_user])
    await db_session.flush()
    occurred_at = datetime(2026, 8, 12, 12, tzinfo=UTC)
    db_session.add_all(
        [
            _event(workspace.id, occurred_at, agent_id=agent.id, user_id=removed_user.id),
            _event(workspace.id, occurred_at, agent_id=None, user_id=None),
        ]
    )
    await db_session.flush()

    agents = await get_usage_breakdown(
        db_session,
        workspace_id=workspace.id,
        dimension=UsageDimension.AGENT,
        from_=datetime(2026, 8, 12, tzinfo=UTC),
        to=datetime(2026, 8, 13, tzinfo=UTC),
    )
    users = await get_usage_breakdown(
        db_session,
        workspace_id=workspace.id,
        dimension=UsageDimension.USER,
        from_=datetime(2026, 8, 12, tzinfo=UTC),
        to=datetime(2026, 8, 13, tzinfo=UTC),
    )

    assert {row.label for row in agents.rows} == {"Removed agent", "Unattributed"}
    assert {row.label for row in users.rows} == {"Removed user", "Unattributed"}


@pytest.mark.parametrize(
    ("from_", "to"),
    [
        (
            datetime(2026, 1, 2, tzinfo=UTC),
            datetime(2026, 1, 1, tzinfo=UTC),
        ),
        (
            datetime(2026, 1, 1),  # noqa: DTZ001 - deliberately naive
            datetime(2026, 1, 2),  # noqa: DTZ001 - deliberately naive
        ),
    ],
)
def test_range_validation_rejects_invalid_ranges(from_: datetime, to: datetime) -> None:
    with pytest.raises(AppValidationError):
        resolve_usage_range(from_, to)
