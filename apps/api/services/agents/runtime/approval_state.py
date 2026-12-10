# apps/api/services/agents/runtime/approval_state.py

"""Serialize and rehydrate suspended approval state for an agent run."""

from dataclasses import asdict, dataclass
from typing import Any
from uuid import UUID, uuid4

from pydantic import TypeAdapter
from pydantic_ai import DeferredToolRequests
from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_core import to_jsonable_python
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import ConflictError
from models.agent_run import AgentRun
from models.conversation import Conversation
from services.agents.runtime.approval_identity import (
    APPROVAL_BATCH_KEY,
    invalid_approval_state,
    proposal_digest,
    validate_approval_identity_metadata,
)
from services.agents.runtime.persistence import HistorySpan, load_captured_history_span

APPROVAL_STATE_METADATA_KEY = "approval_state"
APPROVAL_STATE_VERSION = 2
# Version 1 stored a full copy of the history; runs paused before version 2 still resume.
_STORED_HISTORY_VERSION = 1

_DEFERRED_REQUESTS_ADAPTER = TypeAdapter(DeferredToolRequests)


@dataclass(frozen=True)
class SuspendedRunState:
    """Rehydratable state for a run waiting on tool approval."""

    deferred_tool_requests: DeferredToolRequests
    pending_tool_call_ids: list[str]
    approval_batch_id: UUID
    history_span: HistorySpan | None = None
    stored_history: list[ModelMessage] | None = None


def build_suspended_run_metadata(
    *,
    run: AgentRun,
    conversation: Conversation,
    history_span: HistorySpan,
    deferred_tool_requests: DeferredToolRequests,
) -> dict[str, Any]:
    """Return run metadata with a fresh approval-state snapshot."""
    metadata = dict(run.metadata_json or {})
    metadata.pop("approval_continuation", None)
    metadata[APPROVAL_STATE_METADATA_KEY] = {
        "version": APPROVAL_STATE_VERSION,
        APPROVAL_BATCH_KEY: str(uuid4()),
        "run_id": str(run.id),
        "conversation_id": str(conversation.id),
        "agent_id": str(run.agent_id),
        "history_span": asdict(history_span),
        "deferred_tool_requests": to_jsonable_python(deferred_tool_requests),
        "pending_tool_call_ids": pending_tool_call_ids(deferred_tool_requests),
    }
    return metadata


def clear_suspended_run_metadata(run: AgentRun) -> dict[str, Any] | None:
    """Return run metadata with every approval resume artifact removed."""
    metadata = dict(run.metadata_json or {})
    metadata.pop(APPROVAL_STATE_METADATA_KEY, None)
    metadata.pop("code_mode_state", None)
    metadata.pop("approval_continuation", None)
    return metadata or None


def load_suspended_run_state(run: AgentRun) -> SuspendedRunState:
    """Load and validate the approval-state snapshot stored on an agent run."""
    raw = (run.metadata_json or {}).get(APPROVAL_STATE_METADATA_KEY)
    if not isinstance(raw, dict):
        raise ConflictError(
            "Agent run has no suspended approval state",
            conflicting_resource="agent_run",
            details={"run_id": str(run.id), "run_status": run.status},
        )

    version = raw.get("version")
    if version not in {APPROVAL_STATE_VERSION, _STORED_HISTORY_VERSION}:
        raise ConflictError(
            "Agent run approval state version is not supported",
            conflicting_resource="agent_run",
            details={
                "run_id": str(run.id),
                "approval_state_version": str(raw.get("version")),
                "supported_version": str(APPROVAL_STATE_VERSION),
            },
        )

    if raw.get("run_id") != str(run.id):
        raise ConflictError(
            "Agent run approval state does not belong to this run",
            conflicting_resource="agent_run",
            details={"run_id": str(run.id), "approval_state_run_id": str(raw.get("run_id"))},
        )
    if raw.get("conversation_id") != str(run.conversation_id):
        raise ConflictError(
            "Agent run approval state does not belong to this conversation",
            conflicting_resource="agent_run",
            details={
                "run_id": str(run.id),
                "conversation_id": str(run.conversation_id),
                "approval_state_conversation_id": str(raw.get("conversation_id")),
            },
        )
    if raw.get("agent_id") != str(run.agent_id):
        raise ConflictError(
            "Agent run approval state does not belong to this agent",
            conflicting_resource="agent_run",
            details={
                "run_id": str(run.id),
                "agent_id": str(run.agent_id),
                "approval_state_agent_id": str(raw.get("agent_id")),
            },
        )

    batch_id = validate_approval_identity_metadata(raw)

    try:
        history_span = (
            HistorySpan(**raw["history_span"]) if version == APPROVAL_STATE_VERSION else None
        )
        stored_history = (
            list(ModelMessagesTypeAdapter.validate_python(raw["message_history"]))
            if version == _STORED_HISTORY_VERSION
            else None
        )
        deferred_tool_requests = _DEFERRED_REQUESTS_ADAPTER.validate_python(
            raw["deferred_tool_requests"]
        )
    except Exception as exc:
        raise ConflictError(
            "Agent run approval state cannot be rehydrated",
            conflicting_resource="agent_run",
            details={"run_id": str(run.id), "error": exc.__class__.__name__},
        ) from exc

    pending_ids = pending_tool_call_ids(deferred_tool_requests)
    stored_pending_ids = raw.get("pending_tool_call_ids")
    if stored_pending_ids != pending_ids:
        raise ConflictError(
            "Agent run approval state pending tool ids are inconsistent",
            conflicting_resource="agent_run",
            details={
                "run_id": str(run.id),
                "pending_tool_call_ids": pending_ids,
                "stored_pending_tool_call_ids": stored_pending_ids,
            },
        )

    return SuspendedRunState(
        deferred_tool_requests=deferred_tool_requests,
        pending_tool_call_ids=pending_ids,
        approval_batch_id=batch_id,
        history_span=history_span,
        stored_history=stored_history,
    )


async def load_suspended_message_history(db: AsyncSession, run: AgentRun) -> list[ModelMessage]:
    """Rebuilds the history a paused run resumes from, refusing one that no longer matches."""
    state = load_suspended_run_state(run)
    history = state.stored_history
    if state.history_span is not None:
        history = await load_captured_history_span(
            db,
            conversation_id=run.conversation_id,
            run_id=run.id,
            span=state.history_span,
            keep_open=state.pending_tool_call_ids,
        )
    if history is None or not _has_each_pending_call_once(history, state.deferred_tool_requests):
        raise invalid_approval_state("The conversation changed after this approval was requested")
    return history


def pending_tool_call_ids(requests: DeferredToolRequests) -> list[str]:
    """Return approval tool-call ids in stable order."""
    return [approval.tool_call_id for approval in requests.approvals]


def _has_each_pending_call_once(
    history: list[ModelMessage], requests: DeferredToolRequests
) -> bool:
    """Checks that resuming executes exactly the calls the person reviewed."""
    parts_by_id: dict[str, list[ToolCallPart | ToolReturnPart]] = {}
    for message in history:
        for part in message.parts:
            if isinstance(part, ToolCallPart | ToolReturnPart):
                parts_by_id.setdefault(part.tool_call_id, []).append(part)
    for call in requests.approvals:
        matches = parts_by_id.get(call.tool_call_id, [])
        if (
            len(matches) != 1
            or not isinstance(matches[0], ToolCallPart)
            or matches[0].tool_name != call.tool_name
            or proposal_digest(matches[0].args_as_dict()) != proposal_digest(call.args_as_dict())
        ):
            return False
    return True
