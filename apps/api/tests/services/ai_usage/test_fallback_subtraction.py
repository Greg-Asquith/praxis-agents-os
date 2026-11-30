# apps/api/tests/services/ai_usage/test_fallback_subtraction.py

"""Invocation attribution remains independent of child commit timing."""

from pydantic_ai.usage import RequestUsage, RunUsage
from sqlalchemy import select

from models.agent_run import AgentRun
from models.ai_usage_event import AIUsageEvent
from services.ai_usage.agent_run_accounting import AgentRunMeteringContext
from services.ai_usage.record_agent_run_fallback import record_agent_run_fallback
from services.ai_usage.utils import usage_values
from tests.support.scenario import build_scenario_agent


async def test_child_usage_is_subtracted_before_any_child_ledger_commit(db_session_factory):
    context = await build_scenario_agent(db_session_factory)
    shared = RunUsage(
        input_tokens=100, cache_read_tokens=10, cache_write_tokens=5, output_tokens=40, requests=2
    )
    parent = AgentRunMeteringContext(
        baseline=usage_values(shared), usage=shared, provider="openai", model="parent"
    )
    shared.input_tokens += 10
    shared.cache_read_tokens += 2
    shared.cache_write_tokens += 1
    shared.output_tokens += 3
    shared.requests += 1
    child = AgentRunMeteringContext(
        baseline=usage_values(shared),
        usage=shared,
        provider="google",
        model="child",
        parent=parent,
    )
    shared.input_tokens += 25
    shared.cache_read_tokens += 4
    shared.cache_write_tokens += 2
    shared.output_tokens += 7
    shared.requests += 2
    assert child.freeze()["input_tokens"] == 25
    shared.input_tokens += 5
    shared.cache_read_tokens += 1
    shared.cache_write_tokens += 1
    shared.output_tokens += 4
    shared.requests += 1
    assert child.freeze()["input_tokens"] == 25
    assert parent.freeze()["input_tokens"] == 15
    shared.input_tokens += 99
    async with db_session_factory() as db:
        run = await db.get(AgentRun, context.run_id)
        assert await record_agent_run_fallback(db, run=run, metering=parent)
        assert await record_agent_run_fallback(db, run=run, metering=parent)
        [event] = (
            await db.scalars(select(AIUsageEvent).where(AIUsageEvent.run_id == run.id))
        ).all()
        assert (
            event.input_tokens,
            event.cache_read_tokens,
            event.cache_write_tokens,
            event.output_tokens,
            event.requests,
            event.model,
        ) == (15, 3, 2, 7, 2, "parent")


def test_child_and_grandchild_freeze_aggregate_each_interval_once():
    shared = RunUsage()
    parent = AgentRunMeteringContext(
        baseline=usage_values(shared), usage=shared, provider="openai", model="parent"
    )
    shared.input_tokens += 3
    child = AgentRunMeteringContext(
        baseline=usage_values(shared), usage=shared, provider="google", model="child", parent=parent
    )
    shared.input_tokens += 7
    grandchild = AgentRunMeteringContext(
        baseline=usage_values(shared),
        usage=shared,
        provider="google",
        model="grandchild",
        parent=child,
    )
    shared.input_tokens += 11
    assert grandchild.freeze()["input_tokens"] == 11
    assert child.freeze()["input_tokens"] == 7
    assert child.freeze()["input_tokens"] == 7
    assert parent.freeze()["input_tokens"] == 3


async def test_long_context_responses_settle_as_a_second_row_once(db_session_factory):
    context = await build_scenario_agent(db_session_factory)
    shared = RunUsage()
    parent = AgentRunMeteringContext(
        baseline=usage_values(shared),
        usage=shared,
        provider="anthropic",
        model="claude-haiku-5-5",
        region="eu",
    )

    def respond(metering: AgentRunMeteringContext, input_tokens: int, output_tokens: int) -> None:
        usage = RequestUsage(input_tokens=input_tokens, output_tokens=output_tokens)
        shared.incr(usage)
        shared.requests += 1
        metering.record_response(usage)

    # Haiku 5.5's threshold is "over 100,000", so a prompt of exactly 100,000 is standard.
    respond(parent, 100_000, 10)
    child = AgentRunMeteringContext(
        baseline=usage_values(shared),
        usage=shared,
        provider="anthropic",
        model="claude-haiku-5-5",
        parent=parent,
    )
    respond(child, 150_000, 20)
    child.freeze()
    respond(parent, 100_001, 30)

    async with db_session_factory() as db:
        run = await db.get(AgentRun, context.run_id)
        assert await record_agent_run_fallback(db, run=run, metering=parent)
        assert await record_agent_run_fallback(db, run=run, metering=parent)
        rows = (await db.scalars(select(AIUsageEvent).where(AIUsageEvent.run_id == run.id))).all()

    by_tier = {
        row.details["context_tier"]: (row.input_tokens, row.output_tokens, row.requests)
        for row in rows
    }
    assert len(rows) == 2
    assert by_tier == {"standard": (100_000, 10, 1), "long": (100_001, 30, 1)}
    assert {row.details["region"] for row in rows} == {"eu"}
