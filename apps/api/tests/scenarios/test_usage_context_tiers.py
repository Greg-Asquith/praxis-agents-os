# apps/api/tests/scenarios/test_usage_context_tiers.py

"""Agent runs classify each model response by its prompt size as the run records usage."""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.database import set_session_tenant_context
from models.ai_usage_event import AIUsageEvent
from services.ai_usage import utils as ai_usage_utils
from tests.support.scenario import build_scenario_agent, run_scenario, scripted_model

pytestmark = pytest.mark.asyncio


async def test_run_records_responses_over_the_threshold_as_long_context(
    committed_db_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The scripted model reports 50 input tokens for every streamed request.
    monkeypatch.setattr(ai_usage_utils, "long_context_threshold", lambda *_args: 49)
    context = await build_scenario_agent(committed_db_session_factory)

    await run_scenario(committed_db_session_factory, context, model=scripted_model(turns=["Done."]))

    async with committed_db_session_factory() as verify:
        await set_session_tenant_context(verify, workspace_id=context.workspace_id)
        [row] = (
            await verify.scalars(select(AIUsageEvent).where(AIUsageEvent.run_id == context.run_id))
        ).all()
    assert row.details["context_tier"] == "long"
    assert (row.input_tokens, row.requests) == (50, 1)
    assert "region" not in row.details
