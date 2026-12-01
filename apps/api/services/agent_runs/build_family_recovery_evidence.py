# apps/api/services/agent_runs/build_family_recovery_evidence.py

"""Copies bounded action references before executable approval state is cleared."""

from contextlib import suppress
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import ConflictError
from models.agent_run import AgentRun
from models.audit_event import AuditEvent
from models.media_generation import MediaGeneration
from services.agent_runs.continuation_state import denied_approval_calls
from services.agents.runtime.approval_state import load_suspended_run_state
from services.agents.runtime.code_mode.approval import code_mode_nested_call
from services.agents.runtime.execution_control import InterruptionReason
from services.audit_events import AuditResourceType, AuditStatus

RECOVERY_ERROR_CODE = "agent_run_resume_requires_recovery"
RecoveryReason = Literal["execution_interrupted", "child_unavailable", "workflow_state_unavailable"]
MAX_RECOVERY_ACTIONS = 25
MAX_RECOVERY_CHILDREN = 128
MAX_RECOVERY_CHECKPOINTS = 25
MAX_RECOVERY_WRITE_ROWS = 100
# Failure codes that stop execution before the model can observe approved results.
INTERRUPTION_ERROR_CODES = frozenset(
    {
        RECOVERY_ERROR_CODE,
        "code_mode_resume_requires_recovery",
        "delegation_requires_recovery",
        "schedule_execution_abandoned",
        "run_abandoned",
        *(reason.value for reason in InterruptionReason),
    }
)


def recovery_required(*, error_code: str | None, evidence: dict[str, Any]) -> bool:
    """Decides whether a failure leaves approved effects in doubt.

    An interruption always requires review because the model never received the
    approved results. An ordinary failure requires review only when the evidence
    still lists uncertain actions, references it cannot resolve, or was truncated.
    """
    if error_code is None or error_code in INTERRUPTION_ERROR_CODES:
        return True
    recovery = evidence.get("recovery")
    if not isinstance(recovery, dict):
        return True
    if recovery.get("truncated") or recovery.get("unavailable_child_run_ids"):
        return True
    actions = recovery.get("actions")
    if not isinstance(actions, list):
        return True
    return any(
        isinstance(action, dict) and action.get("status") == "uncertain" for action in actions
    )


async def build_family_recovery_evidence(
    db: AsyncSession, *, family: list[AgentRun], reason: RecoveryReason = "execution_interrupted"
) -> dict[str, Any]:
    """Returns safe completed and uncertain references without copying tool payloads."""
    root = family[0]
    actions: dict[tuple[str, str], dict[str, str]] = {}
    saved_evidence_truncated = False
    referenced_children: set[str] = set()
    reservation = (root.metadata_json or {}).get("approval_continuation")
    if isinstance(reservation, dict) and isinstance(reservation.get("child_batches"), dict):
        for child_id in list(reservation["child_batches"])[:1024]:
            try:
                referenced_children.add(str(UUID(str(child_id))))
            except (ValueError, TypeError):
                continue
    for run in family:
        denied_calls = denied_approval_calls(root=root, run=run)
        recovery = (run.completion_json or {}).get("recovery")
        if isinstance(recovery, dict) and recovery.get("truncated") is True:
            saved_evidence_truncated = True
        saved_actions = recovery.get("actions") if isinstance(recovery, dict) else None
        for action in (
            saved_actions[:MAX_RECOVERY_ACTIONS] if isinstance(saved_actions, list) else []
        ):
            if (
                isinstance(action, dict)
                and action.get("owner_run_id") == str(run.id)
                and isinstance(action.get("tool_call_id"), str)
                and isinstance(action.get("tool_name"), str)
                and action.get("status") in {"completed", "uncertain"}
            ):
                key = (str(run.id), action["tool_call_id"][:256])
                actions[key] = {
                    "owner_run_id": key[0],
                    "tool_call_id": key[1],
                    "tool_name": action["tool_name"][:100],
                    "status": action["status"],
                }
        workflow = (run.metadata_json or {}).get("code_mode_state")
        if isinstance(workflow, dict) and workflow.get("run_id") == str(run.id):
            effects = workflow.get("executed_effects")
            for effect in effects[:1024] if isinstance(effects, list) else []:
                if not isinstance(effect, dict):
                    continue
                call_id, name = effect.get("nested_call_id"), effect.get("tool_name")
                if not isinstance(call_id, str) or not isinstance(name, str):
                    continue
                key = (str(run.id), call_id[:256])
                actions[key] = {
                    "owner_run_id": key[0],
                    "tool_call_id": key[1],
                    "tool_name": name[:100],
                    "status": "completed",
                }
        try:
            state = load_suspended_run_state(run)
        except ConflictError:
            continue
        for call in state.deferred_tool_requests.approvals:
            metadata = state.deferred_tool_requests.metadata.get(call.tool_call_id)
            if isinstance(metadata, dict) and metadata.get("kind") == "delegated_child_run":
                with suppress(ValueError, TypeError):
                    referenced_children.add(str(UUID(str(metadata.get("child_run_id")))))
                continue
            leaf = code_mode_nested_call(metadata) or call
            if leaf.tool_call_id in denied_calls:
                continue
            key = (str(run.id), leaf.tool_call_id[:256])
            actions.setdefault(
                key,
                {
                    "owner_run_id": key[0],
                    "tool_call_id": key[1],
                    "tool_name": leaf.tool_name[:100],
                    "status": "uncertain",
                },
            )
    checkpoints, open_operations, checkpoints_truncated = await _external_write_evidence(
        db, root=root, runs=family
    )
    for key, name in open_operations.items():
        actions.setdefault(
            key,
            {
                "owner_run_id": key[0],
                "tool_call_id": key[1],
                "tool_name": name,
                "status": "uncertain",
            },
        )
    for key, name, charge in await _open_paid_calls(db, root=root, family=family):
        action = actions.setdefault(
            key,
            {
                "owner_run_id": key[0],
                "tool_call_id": key[1],
                "tool_name": name,
                "status": "uncertain",
            },
        )
        if charge:
            action["possible_charge_usd"] = charge
    rows = await db.execute(
        select(
            AuditEvent.details["run_id"].astext,
            AuditEvent.resource_id,
            AuditEvent.tool_name,
            AuditEvent.details["outcome"].astext,
        )
        .where(
            AuditEvent.workspace_id == root.workspace_id,
            AuditEvent.actor_user_id == root.user_id,
            AuditEvent.resource_type == "tool_call",
            AuditEvent.details["run_id"].astext.in_([str(run.id) for run in family]),
            AuditEvent.details["outcome"].astext.in_(["completed", "unverified_mutation"]),
        )
        .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id)
        .limit(MAX_RECOVERY_ACTIONS + 1)
    )
    audit_rows = list(rows)
    # Completed audit records supersede uncertainty, including saved workflow leaves.
    for owner, call_id, name, outcome in audit_rows:
        if not call_id or not name:
            continue
        key = (owner, call_id[:256])
        actions[key] = {
            "owner_run_id": owner,
            "tool_call_id": key[1],
            "tool_name": name[:100],
            "status": "completed" if outcome == "completed" else "uncertain",
        }
    for key, action in actions.items():
        if key in checkpoints:
            action["checkpoints"] = checkpoints[key][:MAX_RECOVERY_CHECKPOINTS]
            checkpoints_truncated |= len(checkpoints[key]) > MAX_RECOVERY_CHECKPOINTS
    ordered = sorted(
        actions.values(),
        key=lambda action: (
            action["status"] != "completed",
            action["owner_run_id"],
            action["tool_call_id"],
        ),
    )
    unavailable_children = sorted(referenced_children - {str(run.id) for run in family})
    return {
        "error_code": RECOVERY_ERROR_CODE,
        "recovery": {
            "reason": reason,
            "root_run_id": str(root.id),
            "root_conversation_id": str(root.conversation_id),
            "children": [
                {"run_id": str(run.id), "conversation_id": str(run.conversation_id)}
                for run in family[1 : MAX_RECOVERY_CHILDREN + 1]
            ],
            "actions": ordered[:MAX_RECOVERY_ACTIONS],
            "unavailable_child_run_ids": unavailable_children[:MAX_RECOVERY_CHILDREN],
            "truncated": (
                saved_evidence_truncated
                or checkpoints_truncated
                or len(ordered) > MAX_RECOVERY_ACTIONS
                or len(audit_rows) > MAX_RECOVERY_ACTIONS
                or len(family) - 1 > MAX_RECOVERY_CHILDREN
                or len(unavailable_children) > MAX_RECOVERY_CHILDREN
            ),
        },
    }


async def _open_paid_calls(
    db: AsyncSession, *, root: AgentRun, family: list[AgentRun]
) -> list[tuple[tuple[str, str], str, str | None]]:
    """Returns paid media calls still open, with the estimate the approver saw.

    The provider may still finish or bill one; a sweep settles it once the run has stopped.
    """
    rows = await db.execute(
        select(
            MediaGeneration.run_id,
            MediaGeneration.tool_call_id,
            MediaGeneration.task,
            MediaGeneration.request["estimated_cost_usd"].astext,
        )
        .where(
            MediaGeneration.workspace_id == root.workspace_id,
            MediaGeneration.run_id.in_([run.id for run in family]),
            MediaGeneration.status.in_(["requested", "running"]),
        )
        .order_by(MediaGeneration.created_at)
        .limit(MAX_RECOVERY_ACTIONS)
    )
    return [
        (
            (str(run_id), call_id[:256]),
            "edit_video" if task == "edit_video" else "generate_video",
            charge,
        )
        for run_id, call_id, task, charge in rows
    ]


async def has_open_external_write(
    db: AsyncSession, *, root: AgentRun, runs: list[AgentRun]
) -> bool:
    """Reports whether these runs may have stopped inside an external integration write.

    A bounded window that fills up counts as open, because an older write may be unsettled.
    """
    _checkpoints, open_operations, truncated = await _external_write_evidence(
        db, root=root, runs=runs
    )
    return bool(open_operations) or truncated


async def _external_write_evidence(
    db: AsyncSession, *, root: AgentRun, runs: list[AgentRun]
) -> tuple[dict[tuple[str, str], list[dict[str, Any]]], dict[tuple[str, str], str], bool]:
    """Returns the latest external IDs per item, and calls whose writes never settled.

    An external write commits a pending row before it calls the provider; checkpoints
    and the terminal row point back to it through ``related_event_id``. A write whose
    rows are all pending stopped mid-way, so its effect is in doubt.
    """
    rows = await db.execute(
        select(
            AuditEvent.id,
            AuditEvent.audit_rollup_run_id,
            AuditEvent.audit_rollup_tool_call_id,
            AuditEvent.details["related_event_id"].astext,
            AuditEvent.tool_name,
            AuditEvent.status,
            AuditEvent.details["checkpoints"],
        )
        .where(
            AuditEvent.workspace_id == root.workspace_id,
            AuditEvent.audit_rollup_run_id.in_([str(run.id) for run in runs]),
            AuditEvent.audit_rollup_tool_call_id.is_not(None),
            AuditEvent.requested_by_user_id == root.user_id,
            AuditEvent.resource_type == AuditResourceType.INTEGRATION_RESOURCE,
            or_(
                AuditEvent.status == AuditStatus.PENDING,
                AuditEvent.details["related_event_id"].astext.is_not(None),
            ),
        )
        .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
        .limit(MAX_RECOVERY_WRITE_ROWS + 1)
    )
    audit_rows = list(rows)
    latest: dict[tuple[str, str], dict[tuple[str, str, int], dict[str, Any]]] = {}
    writes: dict[str, tuple[tuple[str, str], str]] = {}
    settled: set[str] = set()
    # Oldest first, so a later checkpoint for the same item replaces an earlier one.
    for row_id, owner, call_id, related_id, name, status, saved in reversed(
        audit_rows[:MAX_RECOVERY_WRITE_ROWS]
    ):
        if not name:
            continue
        write_id = related_id or str(row_id)
        key = (owner, call_id[:256])
        writes.setdefault(write_id, (key, name[:100]))
        if status != AuditStatus.PENDING:
            settled.add(write_id)
        for item in saved if isinstance(saved, list) else []:
            item_key = (write_id, item["group_key"], item["intent_index"])
            latest.setdefault(key, {})[item_key] = item
    open_operations = {
        key: name for write_id, (key, name) in writes.items() if write_id not in settled
    }
    return (
        {key: list(items.values()) for key, items in latest.items()},
        open_operations,
        len(audit_rows) > MAX_RECOVERY_WRITE_ROWS,
    )
