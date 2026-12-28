# apps/api/tests/scenarios/test_envelopes.py

"""Server-minted run-envelope scenarios for external writes."""

from types import SimpleNamespace

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from services.agents.runtime.artifact_call import ARTIFACT_CALL_KEY
from services.agents.runtime.dispatch import ARTIFACT_DENIAL_MESSAGE, check_envelope
from services.agents.runtime.envelope import RunEnvelope
from services.agents.runtime.tools.contract import TOOL_EFFECT_WRITE, RuntimeToolDefinition
from tests.support.scenario import (
    ToolCall,
    ToolTurn,
    build_scenario_agent,
    run_scenario,
    scripted_model,
)


async def test_scheduled_external_write_requires_approval(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    context = await build_scenario_agent(
        db_session_factory,
        tool_names=["scenario_external_write"],
        trigger="scheduled",
        metadata={"envelope": {"side_effect_policy": "require_approval"}},
    )

    result = await run_scenario(
        db_session_factory,
        context,
        model=scripted_model(
            turns=[ToolTurn((ToolCall("scenario_external_write", {"value": "scheduled"}),))]
        ),
    )

    assert result.run.status == "awaiting_approval"
    [audit] = result.audit_rows
    assert audit.status == "pending"
    assert audit.details["outcome"] == "approval_requested"
    assert "tool.approval_required" in result.event_names()


async def test_deny_envelope_blocks_external_write_and_audits_denial(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    context = await build_scenario_agent(
        db_session_factory,
        tool_names=["scenario_external_write"],
        trigger="scheduled",
        metadata={"envelope": {"side_effect_policy": "deny"}},
    )

    result = await run_scenario(
        db_session_factory,
        context,
        model=scripted_model(
            turns=[
                ToolTurn((ToolCall("scenario_external_write", {"value": "blocked"}),)),
                "The run policy denied that write.",
            ]
        ),
    )

    assert result.run.status == "completed"
    [audit] = result.audit_rows
    assert audit.status == "denied"
    assert audit.details["outcome"] == "denied_envelope"
    assert result.output == "The run policy denied that write."


async def test_an_artifact_run_makes_its_one_call_and_asks_before_any_write(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    call = {
        "artifact_id": None,
        "version_id": None,
        "key": "save",
        # A write inside the workspace, which an agent in a conversation makes without asking.
        "tool_name": "scenario_bad_write",
        "args": {},
        "tool_call_id": "artifact-call",
    }
    context = await build_scenario_agent(
        db_session_factory,
        tool_names=["scenario_bad_write", "scenario_external_write"],
        trigger="artifact",
        metadata={ARTIFACT_CALL_KEY: call},
    )

    result = await run_scenario(
        db_session_factory,
        context,
        # Never asked: the server fixed the call when it created the run.
        model=scripted_model(
            turns=[ToolTurn((ToolCall("scenario_external_write", {"value": "other"}),))]
        ),
    )

    assert result.run.status == "awaiting_approval"
    [audit] = result.audit_rows
    assert (audit.details["outcome"], audit.details["approval_ref"]) == (
        "approval_requested",
        "artifact-call",
    )


def test_an_artifact_run_is_refused_a_write_that_cannot_ask() -> None:
    async def save() -> None:
        return None

    definition = RuntimeToolDefinition(
        name="save_quietly",
        function=save,
        description="Save.",
        effect=TOOL_EFFECT_WRITE,
        supports_approval=False,
    )
    deps = SimpleNamespace(envelope=RunEnvelope(principal="artifact"))

    verdict = check_envelope(definition, deps)

    assert verdict.denied_message == ARTIFACT_DENIAL_MESSAGE
