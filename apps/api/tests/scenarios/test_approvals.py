# apps/api/tests/scenarios/test_approvals.py

"""Durable approval suspension, approval, and denial scenarios."""

import json
from collections.abc import AsyncIterator
from dataclasses import replace

import pytest
from pydantic_ai import DeferredToolResults, ToolApproved, ToolDenied
from pydantic_ai.messages import ModelRequest, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.database import set_session_tenant_context
from core.exceptions.general import AppValidationError
from models.agent import Agent
from models.agent_run import AgentRun
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from models.workspace_tool_settings import WorkspaceToolSetting
from services.agent_runs.domain import RUN_STATUS_AWAITING_APPROVAL, RUN_STATUS_FAILED
from services.agent_runs.utils import denial_message_for_model
from services.agent_runs.validate_override_args import validate_and_canonicalize_override_args
from services.agents.runtime.approval_state import (
    APPROVAL_STATE_METADATA_KEY,
    load_suspended_run_state,
)
from services.agents.runtime.entity_references.domain import ArtifactReference
from services.agents.runtime.tools.contract import ToolFieldPresentation, ToolPresentation
from services.agents.runtime.tools.registry import RUNTIME_TOOL_CATALOG
from services.artifacts import create_artifact, get_artifact
from tests.factories import build_conversation
from tests.support.approvals import ScenarioDecision, compile_scenario_decisions, suspended_history
from tests.support.scenario import (
    ToolCall,
    ToolTurn,
    build_scenario_agent,
    next_scenario_run,
    run_scenario,
    scripted_model,
)


async def test_approval_suspend_then_override_args_and_execute(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    context = await build_scenario_agent(
        db_session_factory,
        tool_names=["scenario_external_write"],
        tool_policies={"scenario_external_write": "approval"},
    )
    model = scripted_model(
        turns=[
            ToolTurn((ToolCall("scenario_external_write", {"value": ""}, "approval-call"),)),
            "The approved write completed.",
        ]
    )

    suspended = await run_scenario(db_session_factory, context, model=model)

    assert suspended.run.status == RUN_STATUS_AWAITING_APPROVAL
    assert APPROVAL_STATE_METADATA_KEY in suspended.run.metadata_json
    [pending] = suspended.audit_rows
    assert pending.details["outcome"] == "approval_requested"
    state = load_suspended_run_state(suspended.run)

    resumed = await run_scenario(
        db_session_factory,
        context,
        model=model,
        prompt=None,
        expected_status=RUN_STATUS_AWAITING_APPROVAL,
        message_history=await suspended_history(db_session_factory, suspended.run),
        deferred_tool_results=DeferredToolResults(
            approvals={
                state.pending_tool_call_ids[0]: ToolApproved(override_args={"value": "approved"})
            }
        ),
    )

    assert resumed.run.status == "completed"
    assert APPROVAL_STATE_METADATA_KEY not in (resumed.run.metadata_json or {})
    assert {row.details["outcome"] for row in resumed.audit_rows} == {
        "approval_requested",
        "completed",
    }
    persisted = json.dumps([message.parts for message in resumed.messages])
    assert '"ok": true' in persisted
    assert resumed.output == "The approved write completed."


async def test_workspace_approval_policy_suspends_an_inheriting_agent_until_approved(
    db_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executed: list[str] = []

    async def write(value: str) -> dict[str, bool]:
        executed.append(value)
        return {"ok": True}

    definition = replace(RUNTIME_TOOL_CATALOG["scenario_external_write"], function=write)
    assert definition.default_policy == "auto"
    monkeypatch.setitem(RUNTIME_TOOL_CATALOG, definition.name, definition)
    # The agent has no override, so the stored workspace policy decides.
    context = await build_scenario_agent(db_session_factory, tool_names=[definition.name])
    async with db_session_factory() as db:
        db.add(
            WorkspaceToolSetting(
                workspace_id=context.workspace_id, tool_name=definition.name, policy="approval"
            )
        )
        await db.commit()
    model = scripted_model(
        turns=[
            ToolTurn((ToolCall(definition.name, {"value": "sent"}, "workspace-policy-call"),)),
            "The approved write completed.",
        ]
    )

    suspended = await run_scenario(db_session_factory, context, model=model)

    assert suspended.run.status == RUN_STATUS_AWAITING_APPROVAL
    assert executed == []
    [pending] = suspended.audit_rows
    assert pending.workspace_id == context.workspace_id
    assert pending.details["outcome"] == "approval_requested"
    state = load_suspended_run_state(suspended.run)

    resumed = await run_scenario(
        db_session_factory,
        context,
        model=model,
        prompt=None,
        expected_status=RUN_STATUS_AWAITING_APPROVAL,
        message_history=await suspended_history(db_session_factory, suspended.run),
        deferred_tool_results=DeferredToolResults(
            approvals={state.pending_tool_call_ids[0]: ToolApproved()}
        ),
    )

    assert resumed.run.status == "completed"
    assert executed == ["sent"]


async def test_scalar_approval_validates_before_resumed_execution(db_session_factory, monkeypatch):
    original, edited, invalid = "2026-09-08T09:30:45", "2026-09-09T10:15:45", "2026-09-09T10:15Z"
    executed = []

    async def write(value: str) -> dict[str, bool]:
        executed.append(value)
        return {"ok": True}

    definition = replace(
        RUNTIME_TOOL_CATALOG["scenario_external_write"],
        function=write,
        presentation=ToolPresentation(
            arg_fields=(
                ToolFieldPresentation(key="value", label="Value", format="datetime", editable=True),
            )
        ),
    )
    monkeypatch.setitem(RUNTIME_TOOL_CATALOG, definition.name, definition)
    context = await build_scenario_agent(
        db_session_factory,
        tool_names=[definition.name],
        tool_policies={definition.name: "approval"},
    )
    model = scripted_model(
        turns=[
            ToolTurn((ToolCall(definition.name, {"value": original}, "scalar-call"),)),
            "The approved write completed.",
        ]
    )
    suspended = await run_scenario(db_session_factory, context, model=model)
    assert suspended.run.status == RUN_STATUS_AWAITING_APPROVAL
    assert executed == []

    async with db_session_factory() as db:

        async def validate(value):
            canonical = await validate_and_canonicalize_override_args(
                db,
                actor=None,
                workspace=None,
                membership=None,
                run=suspended.run,
                tool_call=ToolCallPart(definition.name, {"value": original}, "scalar-call"),
                override_args={"value": value},
            )

            return ToolApproved(override_args=canonical)

        with pytest.raises(AppValidationError):
            await validate(invalid)
        assert executed == []
        approved = await validate(edited)
    resumed = await run_scenario(
        db_session_factory,
        context,
        model=model,
        prompt=None,
        expected_status=RUN_STATUS_AWAITING_APPROVAL,
        message_history=await suspended_history(db_session_factory, suspended.run),
        deferred_tool_results=DeferredToolResults(approvals={"scalar-call": approved}),
    )
    assert resumed.run.status == "completed"
    assert executed == [edited]
    assert type(executed[0]) is type(edited)


async def test_model_reads_which_fields_the_approver_changed(db_session_factory, monkeypatch):
    definition = replace(
        RUNTIME_TOOL_CATALOG["scenario_external_write"],
        presentation=ToolPresentation(
            arg_fields=(ToolFieldPresentation(key="value", label="Value", editable=True),)
        ),
    )
    monkeypatch.setitem(RUNTIME_TOOL_CATALOG, definition.name, definition)
    context = await build_scenario_agent(
        db_session_factory,
        tool_names=[definition.name],
        tool_policies={definition.name: "approval"},
    )
    seen = []
    model = scripted_model(
        turns=[
            ToolTurn(
                (
                    ToolCall(definition.name, {"value": "proposed"}, "edited"),
                    ToolCall(definition.name, {"value": "proposed"}, "unedited"),
                )
            ),
            "Both writes completed.",
        ],
        seen_requests=seen,
    )
    suspended = await run_scenario(db_session_factory, context, model=model)
    async with db_session_factory() as db:
        results = await compile_scenario_decisions(
            db,
            actor=await db.get(User, context.user_id),
            workspace=await db.get(Workspace, context.workspace_id),
            membership=await db.scalar(
                select(WorkspaceMembership).where(
                    WorkspaceMembership.workspace_id == context.workspace_id,
                    WorkspaceMembership.user_id == context.user_id,
                )
            ),
            run=suspended.run,
            decisions=[
                ScenarioDecision("edited", "approved", override_args={"value": "changed"}),
                ScenarioDecision("unedited", "approved"),
            ],
        )

    resumed = await run_scenario(
        db_session_factory,
        context,
        model=model,
        prompt=None,
        expected_status=RUN_STATUS_AWAITING_APPROVAL,
        message_history=await suspended_history(db_session_factory, suspended.run),
        deferred_tool_results=results,
    )

    assert resumed.run.status == "completed"
    returns = {
        part.tool_call_id: part
        for message in seen[-1][0]
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    }
    assert "`value`" in returns["edited"].content["approver_changes"]
    assert returns["edited"].content["result"] == {"ok": True}
    assert returns["unedited"].content == {"ok": True}
    [persisted] = [
        part for part in resumed.tool_returns(definition.name) if part["tool_call_id"] == "edited"
    ]
    assert persisted["metadata"]["public_result"] == {"ok": True}


async def test_agent_discovers_reads_and_updates_artifact_from_another_conversation(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    context = await build_scenario_agent(db_session_factory)
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db,
            workspace_id=context.workspace_id,
            user_id=context.user_id,
        )
        workspace = await db.get(Workspace, context.workspace_id)
        user = await db.get(User, context.user_id)
        agent = await db.get(Agent, context.agent_id)
        assert workspace is not None
        assert user is not None
        assert agent is not None
        earlier_conversation = build_conversation(
            user=user,
            workspace=workspace,
            active_agent_id=agent.id,
        )
        db.add(earlier_conversation)
        await db.flush()
        artifact, _revision = await create_artifact(
            db,
            workspace=workspace,
            title="Quarterly operating review",
            artifact_type="markdown",
            content="# Operating review\n\nOriginal findings.",
            agent=agent,
            conversation=earlier_conversation,
        )
        artifact_id = artifact.id
        reference = ArtifactReference(
            entity_id=artifact.id,
            label=artifact.title,
            description="Markdown artifact",
        ).model_dump(mode="json")
        await db.commit()

    completed = await run_scenario(
        db_session_factory,
        context,
        model=scripted_model(
            turns=[
                ToolTurn((ToolCall("list_artifacts", {"search": "Quarterly"}, "list-artifacts"),)),
                ToolTurn((ToolCall("read_artifact", {"artifact_id": reference}, "read-artifact"),)),
                ToolTurn(
                    (
                        ToolCall(
                            "update_artifact",
                            {
                                "artifact_id": reference,
                                "content": "# Operating review\n\nRevised findings.",
                            },
                            "update-artifact",
                        ),
                    )
                ),
                "I found and revised the existing operating review.",
            ]
        ),
        prompt="Revise the quarterly operating review from the earlier conversation.",
    )

    assert context.agent.tool_names == []
    assert [call["tool_name"] for call in completed.tool_calls()] == [
        "list_artifacts",
        "read_artifact",
        "update_artifact",
    ]
    assert {row.tool_name for row in completed.audit_rows} == {
        "list_artifacts",
        "read_artifact",
        "update_artifact",
    }
    assert completed.output == "I found and revised the existing operating review."
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db,
            workspace_id=context.workspace_id,
            user_id=context.user_id,
        )
        artifact = await get_artifact(
            db,
            workspace_id=context.workspace_id,
            artifact_id=artifact_id,
        )
        assert artifact.conversation_id == context.conversation_id
        assert [revision.revision_number for revision in artifact.versions] == [2, 1]


async def test_approval_denial_is_audited_and_visible_in_persisted_history(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    reason = "The budget is too high."
    context = await build_scenario_agent(
        db_session_factory,
        tool_names=["scenario_external_write"],
        tool_policies={"scenario_external_write": "approval"},
    )
    model = scripted_model(
        turns=[
            ToolTurn((ToolCall("scenario_external_write", {"value": "blocked"}, "deny-call"),)),
            "The user denied the write, so I did not perform it.",
        ]
    )
    suspended = await run_scenario(db_session_factory, context, model=model)
    state = load_suspended_run_state(suspended.run)
    tool_call_id = state.pending_tool_call_ids[0]
    model_message = denial_message_for_model(reason)

    resumed = await run_scenario(
        db_session_factory,
        context,
        model=model,
        prompt=None,
        expected_status=RUN_STATUS_AWAITING_APPROVAL,
        message_history=await suspended_history(db_session_factory, suspended.run),
        deferred_tool_results=DeferredToolResults(
            approvals={tool_call_id: ToolDenied(model_message)},
            metadata={tool_call_id: {"reason": reason}},
        ),
    )

    assert resumed.run.status == "completed"
    assert {row.details["outcome"] for row in resumed.audit_rows} == {
        "approval_requested",
        "denied_approval",
    }
    persisted = json.dumps([message.parts for message in resumed.messages])
    assert model_message in persisted
    persisted_metadata = [message.metadata_json for message in resumed.messages]
    assert any(
        metadata
        and metadata.get("approval_results", {}).get(tool_call_id, {}).get("reason") == reason
        for metadata in persisted_metadata
    )
    denied_audit = next(
        row for row in resumed.audit_rows if row.details["outcome"] == "denied_approval"
    )
    assert denied_audit.details["denial_reason"] == reason
    assert resumed.output == "The user denied the write, so I did not perform it."


async def test_denial_remains_provider_valid_when_continuation_is_interrupted(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    context = await build_scenario_agent(
        db_session_factory,
        tool_names=["scenario_external_write"],
        tool_policies={"scenario_external_write": "approval"},
    )
    suspended = await run_scenario(
        db_session_factory,
        context,
        model=scripted_model(
            turns=[
                ToolTurn((ToolCall("scenario_external_write", {"value": "blocked"}, "deny-call"),))
            ]
        ),
    )
    state = load_suspended_run_state(suspended.run)

    async def interrupted_continuation(
        _messages,
        _info: AgentInfo,
    ) -> AsyncIterator[str]:
        if False:
            yield ""
        raise RuntimeError("continuation interrupted")

    with pytest.raises(RuntimeError, match="continuation interrupted"):
        await run_scenario(
            db_session_factory,
            context,
            model=FunctionModel(
                stream_function=interrupted_continuation,
                model_name="interrupted-denial-continuation",
            ),
            prompt=None,
            expected_status=RUN_STATUS_AWAITING_APPROVAL,
            message_history=await suspended_history(db_session_factory, suspended.run),
            deferred_tool_results=DeferredToolResults(
                approvals={state.pending_tool_call_ids[0]: ToolDenied("User declined the action")}
            ),
        )

    next_context = await next_scenario_run(db_session_factory, context)
    continued = await run_scenario(
        db_session_factory,
        next_context,
        model=scripted_model(turns=["The previous action was denied."]),
        prompt="Continue after the denied action.",
    )

    async with db_session_factory() as db:
        stored_failed_run = await db.get(AgentRun, context.run_id)
        assert stored_failed_run is not None
        assert stored_failed_run.status == RUN_STATUS_FAILED

    denied_results = [
        part
        for message in continued.messages
        for part in message.parts.get("parts", [])
        if part.get("part_kind") == "tool-return"
        and part.get("tool_call_id") == state.pending_tool_call_ids[0]
    ]
    assert len(denied_results) == 1
    assert denied_results[0]["outcome"] == "denied"
    assert continued.run.status == "completed"
