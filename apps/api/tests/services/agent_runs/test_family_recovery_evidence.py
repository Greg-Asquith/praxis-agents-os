# apps/api/tests/services/agent_runs/test_family_recovery_evidence.py

"""Checks truthful action evidence across denial and terminal family settlement."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic_ai import DeferredToolRequests, DeferredToolResults, ToolApproved, ToolDenied
from pydantic_ai.messages import ToolCallPart
from pydantic_core import to_jsonable_python

from models.agent_run import AgentRun
from models.audit_event import AuditEvent
from models.conversation import Conversation
from services.agent_runs.build_family_recovery_evidence import (
    MAX_RECOVERY_WRITE_ROWS,
    build_family_recovery_evidence,
    recovery_required,
)
from services.agent_runs.continuation_state import ApprovalContinuation, store_approval_continuation
from services.agent_runs.settle_run_family import settle_run_family
from services.agents.runtime.approval_state import (
    build_suspended_run_metadata,
    load_suspended_run_state,
)
from services.agents.runtime.code_mode.approval import (
    build_code_mode_approval_metadata,
    build_code_mode_decision_metadata,
)
from tests.factories import build_user
from tests.support.approvals import UNUSED_HISTORY_SPAN
from tests.support.scenario import build_scenario_agent

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def recovery_family(committed_db_session_factory):
    context = await build_scenario_agent(committed_db_session_factory)
    async with committed_db_session_factory() as db:
        root = await db.get(AgentRun, context.run_id)
        conversation = Conversation(
            user_id=root.user_id,
            workspace_id=root.workspace_id,
            created_by=root.user_id,
            active_agent_id=root.agent_id,
        )
        db.add(conversation)
        await db.flush()
        child = AgentRun(
            conversation_id=conversation.id,
            agent_id=root.agent_id,
            workspace_id=root.workspace_id,
            user_id=root.user_id,
            parent_run_id=root.id,
            delegation_depth=1,
            trigger="delegated",
            status="running",
        )
        db.add(child)
        await db.flush()
        for run in (root, child):
            conversation = await db.get(Conversation, run.conversation_id)
            direct = ToolCallPart("write_file", {"content": "private"}, "denied-direct")
            nested = ToolCallPart("write_file", {"content": "private"}, "denied-workflow")
            outer = ToolCallPart("run_code", {"code": "private"}, "outer")
            approved = ToolCallPart("write_file", {"content": "private"}, "approved")
            metadata = {
                "outer": build_code_mode_approval_metadata(
                    outer_tool_call_id="outer", nested_call=nested, reason=None
                )
            }
            calls = [direct, outer, approved]
            run.metadata_json = build_suspended_run_metadata(
                run=run,
                conversation=conversation,
                history_span=UNUSED_HISTORY_SPAN,
                deferred_tool_requests=DeferredToolRequests(approvals=calls, metadata=metadata),
            )
            run.status = "running"
        root_results = DeferredToolResults()
        for run in (root, child):
            state = load_suspended_run_state(run)
            results = DeferredToolResults(
                approvals={
                    "denied-direct": ToolDenied("Do not write"),
                    "outer": ToolApproved(),
                    "approved": ToolApproved(),
                },
                metadata={
                    "outer": build_code_mode_decision_metadata(
                        approval_metadata=state.deferred_tool_requests.metadata["outer"],
                        decision="denied",
                        effective_args={"content": "private"},
                        args_sha256="a" * 64,
                        message="Do not write",
                    )
                },
            )
            if run.id == root.id:
                root_results = results
            else:
                root_results.metadata["delegate"] = {
                    "child_run_id": str(child.id),
                    "child_deferred_tool_results": to_jsonable_python(results),
                }
        store_approval_continuation(
            root,
            ApprovalContinuation(
                generation=uuid4(),
                owner_instance_id=uuid4(),
                approval_revision="a" * 64,
                request_digest="b" * 64,
                child_batches={child.id: load_suspended_run_state(child).approval_batch_id},
                deferred_tool_results=to_jsonable_python(root_results),
                phase="started",
            ),
        )
        await db.flush()
        yield db, root, child


async def test_recovery_excludes_denied_direct_and_workflow_actions(recovery_family):
    db, root, child = recovery_family
    evidence = await build_family_recovery_evidence(db, family=[root, child])
    assert {
        (action["owner_run_id"], action["tool_call_id"], action["status"])
        for action in evidence["recovery"]["actions"]
    } == {(str(run.id), "approved", "uncertain") for run in (root, child)}
    assert "private" not in str(evidence)


@pytest.mark.parametrize("status", ["cancelled", "failed"])
@pytest.mark.parametrize("settle_child_first", [False, True])
async def test_terminal_family_retains_completed_and_uncertain_effects(
    recovery_family, status, settle_child_first
):
    db, root, child = recovery_family
    child.metadata_json = {
        **child.metadata_json,
        "code_mode_state": {
            "run_id": str(child.id),
            "snapshot_b64": "private",
            "executed_effects": [
                {"nested_call_id": "completed", "tool_name": "write_file"},
            ],
        },
    }
    await db.flush()
    if settle_child_first:
        await settle_run_family(db, run_id=child.id, status=status)
        assert "code_mode_state" not in (child.metadata_json or {})
    await settle_run_family(db, run_id=root.id, status=status)
    await db.commit()
    await db.refresh(root)
    assert root.status == status
    assert root.outcome == ("cancelled" if status == "cancelled" else "blocked")
    if status == "cancelled":
        assert root.error_code is None
    actions = root.completion_json["recovery"]["actions"]
    assert {action["tool_call_id"] for action in actions} == {"completed", "approved"}
    assert next(action for action in actions if action["tool_call_id"] == "completed") == {
        "owner_run_id": str(child.id),
        "tool_call_id": "completed",
        "tool_name": "write_file",
        "status": "completed",
    }
    assert "private" not in str(root.completion_json)
    assert "approval_continuation" not in (root.metadata_json or {})
    assert "approval_state" not in (child.metadata_json or {})


def _confirmed_evidence(**overrides):
    recovery = {
        "actions": [{"tool_call_id": "approved", "status": "completed"}],
        "truncated": False,
        "unavailable_child_run_ids": [],
        **overrides,
    }
    return {"error_code": "agent_run_resume_requires_recovery", "recovery": recovery}


@pytest.mark.parametrize(
    ("error_code", "evidence", "expected"),
    [
        ("agent_run_failed", _confirmed_evidence(), False),
        (None, _confirmed_evidence(), True),
        ("run_abandoned", _confirmed_evidence(), True),
        ("agent_run_resume_requires_recovery", _confirmed_evidence(), True),
        (
            "agent_run_failed",
            _confirmed_evidence(actions=[{"tool_call_id": "approved", "status": "uncertain"}]),
            True,
        ),
        ("agent_run_failed", _confirmed_evidence(truncated=True), True),
        ("agent_run_failed", _confirmed_evidence(unavailable_child_run_ids=["child"]), True),
        ("agent_run_failed", {"error_code": "agent_run_failed"}, True),
    ],
)
async def test_recovery_required_only_for_interruptions_or_uncertain_effects(
    error_code, evidence, expected
):
    assert recovery_required(error_code=error_code, evidence=evidence) is expected


async def _confirm_approved_actions(db, *runs: AgentRun) -> None:
    for run in runs:
        db.add(
            AuditEvent(
                workspace_id=run.workspace_id,
                action="execute",
                resource_type="tool_call",
                resource_id="approved",
                status="success",
                summary="approved write completed",
                tool_name="write_file",
                tool_provider="test",
                actor_type="user",
                actor_id=str(run.user_id),
                actor_user_id=run.user_id,
                requested_by_user_id=run.user_id,
                details={"run_id": str(run.id), "outcome": "completed"},
            )
        )
    await db.flush()


async def test_ordinary_failure_with_uncertain_effects_requires_recovery(recovery_family):
    from services.agents.runtime.run_persistence import persist_failed_run

    db, root, _child = recovery_family
    await persist_failed_run(
        db,
        run_id=root.id,
        error_code="agent_run_failed",
        error_message="The agent run failed unexpectedly.",
    )
    await db.refresh(root)
    assert root.error_code == "agent_run_resume_requires_recovery"
    assert root.outcome == "blocked"
    assert any(
        action["status"] == "uncertain" for action in root.completion_json["recovery"]["actions"]
    )


async def test_interruption_after_confirmed_effects_still_requires_recovery(recovery_family):
    db, root, child = recovery_family
    await _confirm_approved_actions(db, root, child)
    await settle_run_family(db, run_id=root.id, error_code="run_abandoned")
    await db.refresh(root)
    assert root.error_code == "agent_run_resume_requires_recovery"
    assert root.outcome == "blocked"
    assert root.completion_json["recovery"]["reason"] == "execution_interrupted"


def _integration_row(
    run: AgentRun,
    call_id: str,
    status: str,
    minute: int,
    *,
    opener: AuditEvent | None = None,
    references: dict | None = None,
    user_id=None,
) -> AuditEvent:
    """Builds an integration audit row as production writes it: openers carry no related ID."""
    details = {
        "run_id": str(run.id),
        "tool_call_id": f"upload-{call_id}",
        "related_event_id": str(opener.id) if opener else None,
    }
    if references is not None:
        details["checkpoints"] = [
            {"group_key": "media:upload", "intent_index": 0, "references": references}
        ]
    return AuditEvent(
        id=uuid4(),
        workspace_id=run.workspace_id,
        occurred_at=datetime(2026, 10, 14, tzinfo=UTC) + timedelta(minutes=minute),
        action="execute",
        resource_type="integration_resource",
        resource_id=str(uuid4()),
        status=status,
        summary="upload_media",
        tool_name="meta_ads_upload_media",
        tool_provider="meta_ads",
        actor_type="agent",
        actor_id=str(run.agent_id),
        requested_by_user_id=user_id or run.user_id,
        details=details,
    )


def _write(run: AgentRun, call_id: str, *statuses: str, references=None, user_id=None):
    """Returns an opener and its later rows, one minute apart."""
    opener = _integration_row(run, call_id, "pending", 0, user_id=user_id)
    return [
        opener,
        *(
            _integration_row(
                run,
                call_id,
                status,
                minute,
                opener=opener,
                references=references and references[minute - 1],
                user_id=user_id,
            )
            for minute, status in enumerate(statuses, start=1)
        ),
    ]


async def test_recovery_lists_every_unsettled_external_write(recovery_family):
    db, root, child = recovery_family
    other_user = build_user(email=f"other-{uuid4().hex}@example.com")
    db.add(other_user)
    await db.flush()
    read = _integration_row(root, "read", "success", 0)
    db.add_all(
        [
            *_write(
                root,
                "checkpointed",
                "pending",
                "pending",
                references=[{"video_id": "101"}, {"video_id": "102"}],
            ),
            *_write(root, "bare"),
            *_write(root, "done", "success"),
            *_write(child, "failed", "pending", "failure", references=[{"video_id": "201"}] * 2),
            *_write(root, "another-user", user_id=other_user.id),
            read,
        ]
    )
    await db.flush()

    evidence = await build_family_recovery_evidence(db, family=[root, child])

    uploads = {
        action["tool_call_id"]: action
        for action in evidence["recovery"]["actions"]
        if action["tool_call_id"].startswith("upload-")
    }
    assert set(uploads) == {"upload-checkpointed", "upload-bare"}
    assert uploads["upload-bare"]["status"] == "uncertain"
    assert "checkpoints" not in uploads["upload-bare"]
    assert uploads["upload-checkpointed"]["status"] == "uncertain"
    assert uploads["upload-checkpointed"]["checkpoints"] == [
        {"group_key": "media:upload", "intent_index": 0, "references": {"video_id": "102"}}
    ]
    assert evidence["recovery"]["truncated"] is False


async def test_recovery_flags_a_full_write_window_as_truncated(recovery_family):
    db, root, _child = recovery_family
    db.add_all(
        [
            row
            for index in range(MAX_RECOVERY_WRITE_ROWS // 2 + 1)
            for row in _write(root, f"{index}", "success")
        ]
    )
    await db.flush()

    evidence = await build_family_recovery_evidence(db, family=[root])

    assert evidence["recovery"]["truncated"] is True
    assert not any(
        action["tool_call_id"].startswith("upload-") for action in evidence["recovery"]["actions"]
    )


async def test_cancelling_inside_an_unapproved_write_keeps_its_evidence(recovery_family):
    db, root, child = recovery_family
    root.metadata_json = {}
    child.metadata_json = {}
    db.add_all(_write(root, "auto"))
    await db.flush()

    await settle_run_family(db, run_id=root.id, status="cancelled")

    assert root.status == "cancelled"
    assert root.error_code is None
    assert [
        (action["tool_call_id"], action["status"])
        for action in root.completion_json["recovery"]["actions"]
    ] == [("upload-auto", "uncertain")]
