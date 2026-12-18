# apps/api/services/agent_runs/utils.py

"""Helpers specific to the agent_runs service."""

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError, ConflictError, NotFoundError
from core.settings import settings
from models.agent import Agent, AgentScheduleRun
from models.agent_run import AgentRun
from models.conversation import Conversation
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.agent_runs.domain import (
    ALL_RUN_OUTCOMES,
    RUN_OUTCOME_BLOCKED,
    RUN_OUTCOME_BUDGET_EXHAUSTED,
    RUN_OUTCOME_CANCELLED,
    RUN_OUTCOME_ERROR,
    RUN_OUTCOME_SUCCESS,
    RUN_STATUS_AWAITING_APPROVAL,
    RUN_STATUS_CANCELLED,
    RUN_STATUS_COMPLETED,
    RUN_STATUS_FAILED,
    RUN_STATUS_RUNNING,
    RUN_TRIGGER_SCHEDULED,
    TERMINAL_RUN_STATUSES,
    RunOutcome,
    can_transition,
)
from services.agent_runs.run_outcome_log import log_run_outcome
from services.agents.runtime.approval_state import clear_suspended_run_metadata
from services.agents.runtime.completion_contract import (
    COMPLETION_REPORT_KEY,
    validate_completion_json,
)

if TYPE_CHECKING:
    from services.agents.runtime.approval_projection import DirectApprovalNode
    from services.agents.runtime.tools.contract import RuntimeToolDefinition, ToolFieldPresentation

MAX_ERROR_MESSAGE_LENGTH = 1000
# Where a review action's display args keep the review fields it acted on.
REVIEWED_ARGS_DISPLAY_KEY = "_reviewed"
BLOCKED_ERROR_CODES = frozenset(
    {
        "approval_expired",
        "agent_run_resume_requires_recovery",
        "delegation_requires_recovery",
        "code_mode_resume_requires_recovery",
        "schedule_execution_abandoned",
    }
)


def denial_message_for_model(reason: str | None) -> str:
    """Returns an explicit tool-denial message for the model."""
    if reason:
        return f"The user declined this action, so it was not performed. Reason: {reason}"
    return "The user declined this action, so it was not performed. No reason was given."


def sanitize_error_message(message: str | None) -> str | None:
    """Collapse whitespace and cap length so error text stays operational, not a dump."""
    if message is None:
        return None
    normalized = " ".join(message.split())
    if not normalized:
        return None
    return normalized[:MAX_ERROR_MESSAGE_LENGTH]


def terminal_run_outcome(target: str, *, error_code: str | None = None) -> RunOutcome:
    """Map a terminal execution state and failure code to its operator verdict."""
    if target == RUN_STATUS_COMPLETED:
        return RUN_OUTCOME_SUCCESS
    if target == RUN_STATUS_CANCELLED:
        return RUN_OUTCOME_CANCELLED
    if target != RUN_STATUS_FAILED:
        raise ValueError(f"Cannot derive an outcome for non-terminal status {target!r}")
    if error_code == "usage_limit_exceeded":
        return RUN_OUTCOME_BUDGET_EXHAUSTED
    if error_code in BLOCKED_ERROR_CODES:
        return RUN_OUTCOME_BLOCKED
    return RUN_OUTCOME_ERROR


def failure_completion_json(error_code: str | None) -> dict[str, str]:
    """Return bounded failure taxonomy without copying exception or provider payloads."""
    return {"error_code": error_code or "agent_run_failed"}


async def transition_run_status(
    db: AsyncSession,
    run: AgentRun,
    target: str,
    *,
    error_code: str | None = None,
    error_message: str | None = None,
    outcome: RunOutcome | None = None,
    completion_json: dict[str, Any] | None = None,
    failure: Mapping[str, object] | None = None,
) -> AgentRun:
    """Validate and apply a status change, stamping the matching timestamp.

    Shared by every lifecycle operation. A no-op when already at target; raises
    ConflictError for any edge not permitted by domain.ALLOWED_TRANSITIONS.
    """
    # Serialize every transition against the durable row. Callers can hold stale
    # ORM objects while cancellation, reaping, or runtime finalization commits in
    # another session; refreshing under a row lock keeps the first terminal
    # transition authoritative.
    await db.flush()
    await db.refresh(run, with_for_update=True)

    if run.status == target:
        return run
    if not can_transition(run.status, target):
        raise ConflictError(
            f"Cannot move agent run from {run.status!r} to {target!r}",
            conflicting_resource="agent_run",
            details={"run_id": str(run.id), "from": run.status, "to": target},
        )

    if target not in TERMINAL_RUN_STATUSES and (outcome is not None or completion_json is not None):
        raise ValueError("outcome and completion_json can only be set on a terminal transition")
    if outcome is not None and outcome not in ALL_RUN_OUTCOMES:
        raise ValueError(f"Unknown agent run outcome {outcome!r}")

    resolved_outcome: RunOutcome | None = None
    validated_completion_json: dict[str, Any] | None = None
    if target in TERMINAL_RUN_STATUSES:
        resolved_outcome = outcome or terminal_run_outcome(target, error_code=error_code)
        validated_completion_json = validate_completion_json(
            completion_json
            if completion_json is not None
            else (failure_completion_json(error_code) if target == RUN_STATUS_FAILED else None)
        )

    now = datetime.now(UTC)
    source_status = run.status
    run.status = target
    # Resuming restarts the runtime clock so approval wait time never counts
    # toward the max-duration reap deadline.
    if target == RUN_STATUS_RUNNING and (
        run.started_at is None or source_status == RUN_STATUS_AWAITING_APPROVAL
    ):
        run.started_at = now
    elif target == RUN_STATUS_COMPLETED:
        run.completed_at = now
    elif target == RUN_STATUS_FAILED:
        run.failed_at = now
        run.error_code = error_code
        run.error_message = sanitize_error_message(error_message)
    expiry_days = settings.AGENT_RUN_APPROVAL_EXPIRY_DAYS
    run.approval_expires_at = (
        now + timedelta(days=expiry_days)
        if target == RUN_STATUS_AWAITING_APPROVAL and expiry_days
        else None
    )
    if target in TERMINAL_RUN_STATUSES:
        reservation = (run.metadata_json or {}).get("approval_continuation")
        # Clear before the audit write autoflushes a final status with a reservation.
        metadata = clear_suspended_run_metadata(run) or {}
        metadata.pop(COMPLETION_REPORT_KEY, None)
        run.metadata_json = metadata or None
        run.outcome = resolved_outcome
        run.completion_json = validated_completion_json
        run.lease_expires_at = None
        if isinstance(reservation, dict):
            await _audit_approval_completion(db, run, reservation, target, resolved_outcome)
    elif target == RUN_STATUS_AWAITING_APPROVAL:
        run.lease_expires_at = None

    await db.flush()
    if target in TERMINAL_RUN_STATUSES:
        # Final statuses never change again, so this is the run's only outcome record.
        log_run_outcome(run, failure=failure)
    return run


def _stringify_details(details: dict[str, UUID | str]) -> dict[str, str]:
    return {key: str(value) for key, value in details.items()}


async def validate_run_context(
    db: AsyncSession,
    *,
    conversation_id: UUID,
    agent_id: UUID,
    workspace_id: UUID,
    user_id: UUID,
) -> None:
    """Ensure the IDs used to create a run all belong to the same scope."""
    conversation = await db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.deleted == False,  # noqa: E712
        )
    )
    if conversation is None:
        raise NotFoundError(
            "Conversation not found",
            resource_type="conversation",
            resource_id=str(conversation_id),
        )

    agent = await db.scalar(
        select(Agent).where(
            Agent.id == agent_id,
            Agent.deleted == False,  # noqa: E712
        )
    )
    if agent is None:
        raise NotFoundError(
            "Agent not found",
            resource_type="agent",
            resource_id=str(agent_id),
        )

    mismatches: dict[str, UUID | str] = {}
    if conversation.workspace_id != workspace_id:
        mismatches["conversation_workspace_id"] = conversation.workspace_id
        mismatches["requested_workspace_id"] = workspace_id
    if conversation.user_id != user_id:
        mismatches["conversation_user_id"] = conversation.user_id
        mismatches["requested_user_id"] = user_id
    if conversation.active_agent_id is not None and conversation.active_agent_id != agent_id:
        mismatches["conversation_active_agent_id"] = conversation.active_agent_id
        mismatches["requested_agent_id"] = agent_id
    if agent.workspace_id != workspace_id:
        mismatches["agent_workspace_id"] = agent.workspace_id
        mismatches["requested_workspace_id"] = workspace_id

    if mismatches:
        raise ConflictError(
            "Agent run context is inconsistent",
            conflicting_resource="agent_run",
            details=_stringify_details(mismatches),
        )


def validate_schedule_run_link(schedule_run: AgentScheduleRun, run: AgentRun) -> None:
    """Ensure a scheduler claim row and generic run describe the same execution."""
    mismatches: dict[str, UUID | str] = {}

    if run.trigger != RUN_TRIGGER_SCHEDULED:
        mismatches["run_trigger"] = run.trigger
        mismatches["expected_trigger"] = RUN_TRIGGER_SCHEDULED
    if schedule_run.agent_run_id is not None and schedule_run.agent_run_id != run.id:
        mismatches["existing_agent_run_id"] = schedule_run.agent_run_id
        mismatches["requested_agent_run_id"] = run.id
    if schedule_run.workspace_id != run.workspace_id:
        mismatches["schedule_run_workspace_id"] = schedule_run.workspace_id
        mismatches["agent_run_workspace_id"] = run.workspace_id
    if schedule_run.user_id != run.user_id:
        mismatches["schedule_run_user_id"] = schedule_run.user_id
        mismatches["agent_run_user_id"] = run.user_id
    if schedule_run.agent_id != run.agent_id:
        mismatches["schedule_run_agent_id"] = schedule_run.agent_id
        mismatches["agent_run_agent_id"] = run.agent_id
    if (
        schedule_run.conversation_id is not None
        and schedule_run.conversation_id != run.conversation_id
    ):
        mismatches["schedule_run_conversation_id"] = schedule_run.conversation_id
        mismatches["agent_run_conversation_id"] = run.conversation_id

    if mismatches:
        raise ConflictError(
            "Schedule run cannot be linked to this agent run",
            conflicting_resource="agent_schedule_run",
            details=_stringify_details(mismatches),
        )


async def _audit_approval_completion(
    db: AsyncSession,
    run: AgentRun,
    reservation: dict[str, Any],
    status: str,
    outcome: RunOutcome | None,
) -> None:
    from services.audit_events.enums import AuditAction, AuditActorType, AuditResourceType
    from services.audit_events.operations import safe_record_operation_audit_event

    generation = reservation.get("generation")
    try:
        generation = str(UUID(str(generation)))
    except (ValueError, TypeError):
        generation = None
    await safe_record_operation_audit_event(
        db,
        workspace_id=run.workspace_id,
        action=AuditAction.UPDATE,
        resource_type=AuditResourceType.AGENT_RUN,
        resource_id=run.id,
        actor_type=AuditActorType.SERVICE,
        requested_by_user_id=run.user_id,
        details={
            "operation": "approval_execution_completed",
            "generation": generation,
            "status": status,
            "outcome": outcome,
        },
    )


def validate_retained_review(leaf: "DirectApprovalNode", args: dict[str, Any]) -> None:
    """Requires explicit review when an opted-in field differs from its reviewed value."""
    from services.agents.runtime.tools.registry import get_runtime_tool_definition

    definition = get_runtime_tool_definition(leaf.call.tool_name)
    if definition is None or not definition.approval_review_fields:
        return
    display = leaf.metadata.get("display_args")
    if not isinstance(display, dict) or "_approval_display_error" in display:
        raise approval_review_required()
    if definition.approval_review_action is not None:
        # Only a completed review action records these, so the proposal alone never passes.
        display = display.get(REVIEWED_ARGS_DISPLAY_KEY)
        if not isinstance(display, dict):
            raise approval_review_required(definition.approval_review_fields[0])
    for key in definition.approval_review_fields:
        field = next(field for field in definition.presentation.arg_fields if field.key == key)
        matches = (
            _matches_structured_review(definition, key, args, display)
            if field.format == "structured"
            else _matches_review(field, args.get(key), display.get(key))
        )
        if not matches:
            raise approval_review_required(key)


def _matches_structured_review(
    definition: "RuntimeToolDefinition",
    key: str,
    selected: dict[str, Any],
    reviewed: dict[str, Any],
) -> bool:
    """Compares a nested field as the tool reads it, so a null option or blank isn't an edit."""
    from pydantic import ValidationError

    model = definition.approval_input_model
    if model is None:
        return False
    try:
        first, second = (
            model.model_validate({name: args[name] for name in model.model_fields if name in args})
            for args in (selected, reviewed)
        )
    except ValidationError:
        return False
    return first.model_dump(mode="json")[key] == second.model_dump(mode="json")[key]


def _matches_review(field: "ToolFieldPresentation", selected: Any, reviewed: Any) -> bool:
    if field.format == "entity" and selected is None:
        return True
    if field.format not in {"entity", "entity_list"}:
        return selected == reviewed
    if field.format == "entity_list" and (selected is None or reviewed is None):
        return selected is None and reviewed is None
    return same_entity_references(field, selected, reviewed)


def same_entity_references(field: "ToolFieldPresentation", first: Any, second: Any) -> bool:
    """Compares an entity field by identity, so display details don't count as a change."""
    from pydantic import ValidationError

    from services.agents.runtime.entity_references.registry import get_entity_resolver

    resolver = get_entity_resolver(field.entity_kind) if field.entity_kind else None
    if resolver is None:
        return False
    if field.format == "entity":
        first, second = [first], [second]
    if not isinstance(first, list) or not isinstance(second, list):
        return False
    adapter = resolver.reference_adapter()
    try:
        return [adapter.validate_python(item).identity() for item in first] == [
            adapter.validate_python(item).identity() for item in second
        ]
    except ValidationError:
        return False


def approval_review_required(field: str = "source") -> AppValidationError:
    return AppValidationError(
        "Review the changed details before approving this action.",
        field=field,
        details={"error_code": "approval_review_required"},
    )


async def build_review_display_args(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    membership: WorkspaceMembership,
    run: AgentRun,
    definition: "RuntimeToolDefinition",
    tool_call_id: str,
    canonical: dict[str, Any],
) -> dict[str, Any]:
    """Projects trusted evidence using the owning conversation's authorised context."""
    from inspect import isawaitable

    from pydantic_ai import ModelRetry

    from services.agents.runtime.context import RunActiveContext, RuntimeDeps
    from services.agents.runtime.entity_references.service import (
        authorize_entity_field,
        authorize_tool_context,
    )
    from services.agents.runtime.envelope import build_run_envelope
    from services.agents.runtime.sinks import NullSink

    lead = next(
        field
        for field in definition.presentation.arg_fields
        if field.key == definition.approval_review_fields[0]
    )
    action = definition.approval_review_action
    if action is not None:
        context = await authorize_tool_context(
            db,
            actor=actor,
            workspace=workspace,
            membership=membership,
            conversation_id=run.conversation_id,
            tool_name=definition.name,
            run=run,
            tool_call_id=tool_call_id,
        )
    else:
        authorized = await authorize_entity_field(
            db,
            actor=actor,
            workspace=workspace,
            membership=membership,
            conversation_id=run.conversation_id,
            tool_name=definition.name,
            field_key=lead.key,
            # A structured field holds several kinds, so its first kind authorises the review.
            entity_kind=lead.entity_kinds[0] if lead.format == "structured" else None,
            run=run,
            tool_call_id=tool_call_id,
        )
        context = authorized.context
    deps = RuntimeDeps(
        db=db,
        user=actor,
        workspace=workspace,
        membership=membership,
        conversation=context.conversation,
        agent=context.agent,
        run=run,
        sink=NullSink(run_id=run.id, conversation_id=run.conversation_id),
        envelope=build_run_envelope(run),
        active_context_state=RunActiveContext(context.active_context),
        delegation_depth=run.delegation_depth,
    )
    try:
        if action is not None:
            display = await action(deps, tool_call_id, canonical)
            return {
                **display,
                REVIEWED_ARGS_DISPLAY_KEY: {
                    key: canonical.get(key) for key in definition.approval_review_fields
                },
            }
        projected = definition.approval_display_args(deps, canonical)
        display = await projected if isawaitable(projected) else projected
    except ModelRetry as exc:
        raise AppValidationError(str(exc), field=lead.key) from exc
    return display
