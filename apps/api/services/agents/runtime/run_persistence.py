# apps/api/services/agents/runtime/run_persistence.py

"""Persist runtime execution outcomes back to agent-run state."""

import logging
from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID

from pydantic import TypeAdapter
from pydantic_ai import DeferredToolRequests
from pydantic_ai.messages import ModelMessagesTypeAdapter
from pydantic_ai.usage import RunUsage
from pydantic_core import to_jsonable_python
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import (
    get_async_db_session_factory,
    set_session_tenant_context,
)
from core.exceptions.general import ConflictError
from models.agent_run import AgentRun
from models.conversation import Conversation, ConversationMessage
from services.agent_runs.await_approval import mark_run_awaiting_approval
from services.agent_runs.complete import complete_agent_run
from services.agent_runs.domain import (
    RUN_OUTCOME_GATE_FAILED,
    RUN_OUTCOME_SUCCESS,
    RUN_STATUS_AWAITING_APPROVAL,
    RUN_STATUS_RUNNING,
    RUN_TRIGGER_EVENT,
    RUN_TRIGGER_SCHEDULED,
    RunOutcome,
    RunUsageSnapshot,
    is_terminal,
)
from services.agent_runs.record_usage import record_run_usage
from services.agent_runs.settle_run_family import lock_run_family, settle_run_family
from services.agents.runtime.approval_identity import APPROVAL_REVISION_KEY
from services.agents.runtime.approval_projection import build_approval_graph, project_approval_graph
from services.agents.runtime.approval_state import (
    APPROVAL_STATE_METADATA_KEY,
    build_suspended_run_metadata,
    clear_suspended_run_metadata,
)
from services.agents.runtime.checkpoint_messages import MessageCheckpoint
from services.agents.runtime.completion_contract import (
    COMPLETION_REPORT_KEY,
    completion_contract_from_run_metadata,
    validate_completion_json,
)
from services.agents.runtime.interrupted_history import (
    TRANSCRIPT_INVOCATION_KEY,
    InterruptedHistory,
)
from services.agents.runtime.load_context import load_run_context
from services.agents.runtime.persist_interrupted_messages import (
    InterruptedHistoryRetryRequiredError,
    persist_interrupted_messages,
)
from services.agents.runtime.persistence import (
    capture_history_span,
    persist_new_messages,
    unpersisted_messages,
)
from services.agents.runtime.staged_tool_content import stage_write_file_approval_content
from services.ai_usage.agent_run_accounting import AgentRunMeteringContext
from services.ai_usage.domain import AIUsageEventData
from services.ai_usage.record_agent_run_fallback import record_agent_run_fallback
from services.ai_usage.record_in_transaction import record_ai_usage_in_transaction

logger = logging.getLogger(__name__)
_RUN_USAGE_ADAPTER = TypeAdapter(RunUsage)


async def persist_suspended_run(
    db: AsyncSession,
    *,
    conversation_id: UUID,
    run_id: UUID,
    terminal_result: Any,
    deferred_tool_requests: DeferredToolRequests,
    client_message_id: str | None,
    skip_initial_user_prompt: bool = False,
    eager_tool_return_ids: set[str] | None = None,
    usage_events: Sequence[AIUsageEventData] = (),
    checkpoint: MessageCheckpoint | None = None,
) -> tuple[AgentRun, int, DeferredToolRequests | None]:
    """Store messages and suspend a running run for human tool approval."""
    run, conversation, _agent = await load_run_context(
        db,
        conversation_id=conversation_id,
        run_id=run_id,
        populate_existing=True,
        lock_run=True,
    )
    if (
        usage_events
        and run.owner_instance_id is not None
        and run.owner_instance_id != _usage_invocation_id(usage_events)
    ):
        await _record_usage_events(db, usage_events)
        await db.commit()
        return run, 0, None
    if is_terminal(run.status):
        final_run, count = await persist_successful_run(
            db,
            conversation_id=conversation_id,
            run_id=run_id,
            terminal_result=terminal_result,
            client_message_id=client_message_id,
            skip_initial_user_prompt=skip_initial_user_prompt,
            eager_tool_return_ids=eager_tool_return_ids,
            usage_events=usage_events,
            checkpoint=checkpoint,
        )
        return final_run, count, None
    if run.status != RUN_STATUS_RUNNING:
        raise ConflictError(
            "Agent run is no longer running",
            conflicting_resource="agent_run",
            details={"run_id": str(run.id), "run_status": run.status},
        )

    new_messages = terminal_result.new_messages()
    staged = await stage_write_file_approval_content(
        workspace_id=run.workspace_id,
        run_id=run.id,
        new_messages=new_messages,
        deferred_tool_requests=deferred_tool_requests,
    )

    if checkpoint is not None:
        staged_messages = ModelMessagesTypeAdapter.dump_python(staged.new_messages, mode="json")
        staged_by_id = {
            row_id: staged_message
            for row_id, original, staged_message in zip(
                checkpoint.row_ids,
                ModelMessagesTypeAdapter.dump_python(new_messages, mode="json"),
                staged_messages,
                strict=False,
            )
            if row_id is not None and original != staged_message
        }
        rows = await db.scalars(
            select(ConversationMessage).where(
                ConversationMessage.id.in_(staged_by_id),
                ConversationMessage.conversation_id == conversation.id,
                ConversationMessage.workspace_id == run.workspace_id,
            )
        )
        for row in rows:
            if row.parts != staged_by_id[row.id]:
                row.parts = staged_by_id[row.id]
    messages_to_persist = unpersisted_messages(
        staged.new_messages,
        persisted_message_count=checkpoint.message_count if checkpoint else 0,
        skip_initial_user_prompt=skip_initial_user_prompt,
        eager_tool_return_ids=eager_tool_return_ids,
    )
    persisted_messages = await persist_new_messages(
        db,
        conversation=conversation,
        run_id=run.id,
        messages=messages_to_persist,
        client_message_id=client_message_id,
    )
    _mark_persisted_invocation(run, usage_events)
    _mark_background_output_unread(
        run,
        conversation,
        persisted_messages_count=len(persisted_messages),
    )
    await record_run_usage(db, run, usage_snapshot(terminal_result.usage))
    await _record_usage_events(db, usage_events)
    run.metadata_json = build_suspended_run_metadata(
        run=run,
        conversation=conversation,
        history_span=await capture_history_span(db, conversation_id=conversation.id, run_id=run.id),
        deferred_tool_requests=staged.deferred_tool_requests,
    )
    await mark_run_awaiting_approval(db, run)
    if run.parent_run_id is None:
        children = await db.scalars(
            select(AgentRun).where(
                AgentRun.parent_run_id == run.id,
                AgentRun.workspace_id == run.workspace_id,
                AgentRun.user_id == run.user_id,
                AgentRun.deleted == False,  # noqa: E712
            )
        )
        projection = project_approval_graph(
            build_approval_graph(run, {child.id: child for child in children})
        )
        metadata = dict(run.metadata_json)
        metadata[APPROVAL_STATE_METADATA_KEY] = {
            **metadata[APPROVAL_STATE_METADATA_KEY],
            APPROVAL_REVISION_KEY: projection.approval_revision,
        }
        run.metadata_json = metadata
    await db.commit()
    return run, len(persisted_messages), staged.deferred_tool_requests


async def persist_successful_run(
    db: AsyncSession,
    *,
    conversation_id: UUID,
    run_id: UUID,
    terminal_result: Any,
    client_message_id: str | None,
    tool_approval_metadata_by_call_id: Mapping[str, Mapping[str, Any]] | None = None,
    skip_initial_user_prompt: bool = False,
    eager_tool_return_ids: set[str] | None = None,
    usage_events: Sequence[AIUsageEventData] = (),
    checkpoint: MessageCheckpoint | None = None,
) -> tuple[AgentRun, int]:
    """Store messages and complete a running run."""
    run, conversation, _agent = await load_run_context(
        db,
        conversation_id=conversation_id,
        run_id=run_id,
        populate_existing=True,
        lock_run=True,
    )
    if (
        usage_events
        and run.owner_instance_id is not None
        and run.owner_instance_id != _usage_invocation_id(usage_events)
    ):
        await _record_usage_events(db, usage_events)
        await db.commit()
        return run, 0
    new_messages = terminal_result.new_messages()
    messages_to_persist = unpersisted_messages(
        new_messages,
        persisted_message_count=checkpoint.message_count if checkpoint else 0,
        skip_initial_user_prompt=skip_initial_user_prompt,
        eager_tool_return_ids=eager_tool_return_ids,
    )
    if is_terminal(run.status):
        # Another actor settled the run mid-flight; keep its verdict but still
        # persist the record of what this execution actually did.
        logger.warning(
            "Agent run was settled terminally during execution; persisting messages only",
            extra={"run_id": str(run.id), "run_status": run.status},
        )
        persisted_messages = await persist_new_messages(
            db,
            conversation=conversation,
            run_id=run.id,
            messages=messages_to_persist,
            client_message_id=client_message_id,
            tool_approval_metadata_by_call_id=tool_approval_metadata_by_call_id,
        )
        _mark_persisted_invocation(run, usage_events)
        await record_run_usage(db, run, usage_snapshot(terminal_result.usage))
        await _record_usage_events(db, usage_events)
        run.metadata_json = clear_suspended_run_metadata(run)
        await db.commit()
        return run, len(persisted_messages)
    if run.status != RUN_STATUS_RUNNING:
        raise ConflictError(
            "Agent run is no longer running",
            conflicting_resource="agent_run",
            details={"run_id": str(run.id), "run_status": run.status},
        )

    persisted_messages = await persist_new_messages(
        db,
        conversation=conversation,
        run_id=run.id,
        messages=messages_to_persist,
        client_message_id=client_message_id,
        tool_approval_metadata_by_call_id=tool_approval_metadata_by_call_id,
    )
    _mark_persisted_invocation(run, usage_events)
    _mark_background_output_unread(
        run,
        conversation,
        persisted_messages_count=len(persisted_messages),
    )
    await record_run_usage(db, run, usage_snapshot(terminal_result.usage))
    await _record_usage_events(db, usage_events)
    family = await lock_run_family(db, run_id=run.id)
    if run.parent_run_id is None and any(not is_terminal(child.status) for child in family[1:]):
        await settle_run_family(
            db,
            run_id=run.id,
            error_code="delegation_requires_recovery",
            error_message="A specialist still needs attention. Review its unfinished work before continuing.",
        )
        await db.commit()
        return run, len(persisted_messages)
    run.metadata_json = clear_suspended_run_metadata(run)
    outcome, completion_json = _successful_run_completion(run)
    await complete_agent_run(
        db,
        run,
        outcome=outcome,
        completion_json=completion_json,
    )
    await db.commit()
    return run, len(persisted_messages)


async def persist_failed_run(
    db: AsyncSession,
    *,
    run_id: UUID,
    error_code: str,
    error_message: str,
    completion_json: dict[str, Any] | None = None,
    metering: AgentRunMeteringContext | None = None,
    owner_instance_id: str | None = None,
    interrupted_history: InterruptedHistory | None = None,
    history_wait: float = 1.0,
    failure: Mapping[str, object] | None = None,
) -> AgentRun | None:
    """Mark a started run failed without losing diagnostic state."""
    family = await lock_run_family(db, run_id=run_id)
    run = next((item for item in family if item.id == run_id), None)
    if run is None:
        await db.commit()
        return None
    owner_instance_id = owner_instance_id or (
        str(metering.invocation_id) if metering is not None else None
    )
    if (
        owner_instance_id is not None
        and run.owner_instance_id is not None
        and run.owner_instance_id != owner_instance_id
    ):
        if metering is not None:
            await _record_usage_events(db, metering.events())
        await db.commit()
        return run
    if run.status == RUN_STATUS_AWAITING_APPROVAL:
        # The suspension commit already saved messages and usage; a later failure keeps it.
        await db.commit()
        return run
    if interrupted_history is not None:
        await persist_interrupted_messages(
            db,
            run=run,
            history=interrupted_history,
            invocation_id=owner_instance_id or run.owner_instance_id,
            history_wait=history_wait,
        )
    await record_agent_run_fallback(db, run=run, metering=metering)
    if metering is not None:
        await record_run_usage(db, run, usage_snapshot(metering.usage))
    if is_terminal(run.status):
        await db.commit()
        return run

    await settle_run_family(
        db,
        run_id=run.id,
        error_code=error_code,
        error_message=error_message,
        failure=failure,
    )
    if completion_json is not None and run.error_code != "agent_run_resume_requires_recovery":
        recovery = (run.completion_json or {}).get("recovery")
        run.completion_json = validate_completion_json(
            {**completion_json, "recovery": recovery} if recovery is not None else completion_json
        )
    await db.commit()
    return run


async def persist_cancelled_run(
    run_id: UUID,
    *,
    workspace_id: UUID,
    user_id: UUID,
    metering: AgentRunMeteringContext | None = None,
    owner_instance_id: str | None = None,
    interrupted_history: InterruptedHistory | None = None,
    history_wait: float = 1.0,
) -> AgentRun | None:
    """Mark a run cancelled in an isolated transaction without raising to unwind code."""
    try:
        session_factory = get_async_db_session_factory()
        async with session_factory() as db:
            await set_session_tenant_context(
                db,
                workspace_id=workspace_id,
                user_id=user_id,
            )
            family = await lock_run_family(db, run_id=run_id)
            run = next((item for item in family if item.id == run_id), None)
            if run is None:
                await db.commit()
                return None
            owner_instance_id = owner_instance_id or (
                str(metering.invocation_id) if metering is not None else None
            )
            if (
                owner_instance_id is not None
                and run.owner_instance_id is not None
                and run.owner_instance_id != owner_instance_id
            ):
                if metering is not None:
                    await _record_usage_events(db, metering.events())
                await db.commit()
                return run
            if interrupted_history is not None:
                await persist_interrupted_messages(
                    db,
                    run=run,
                    history=interrupted_history,
                    invocation_id=owner_instance_id or run.owner_instance_id,
                    history_wait=history_wait,
                )
            await record_agent_run_fallback(db, run=run, metering=metering)
            if metering is not None:
                await record_run_usage(db, run, usage_snapshot(metering.usage))
            if is_terminal(run.status):
                await db.commit()
                return run

            await settle_run_family(db, run_id=run.id, status="cancelled")
            await db.commit()
            return run
    except InterruptedHistoryRetryRequiredError:
        raise
    except Exception:
        logger.warning(
            "Failed to persist cancelled agent run",
            exc_info=True,
            extra={"run_id": str(run_id)},
        )
        return None


def usage_snapshot(usage: Any) -> RunUsageSnapshot:
    """Convert a provider usage object into the run usage columns."""
    raw = to_jsonable_python(usage)
    return RunUsageSnapshot(
        input_tokens=getattr(usage, "input_tokens", None),
        input_tokens_cached=getattr(usage, "cache_read_tokens", None),
        output_tokens=getattr(usage, "output_tokens", None),
        requests=getattr(usage, "requests", None),
        tool_calls=getattr(usage, "tool_calls", None),
        raw_json=raw if isinstance(raw, dict) else {"usage": raw},
    )


def restored_run_usage(run: AgentRun) -> RunUsage:
    """Rehydrate cumulative Pydantic AI usage for an approval continuation."""
    if run.usage_json is None:
        return RunUsage()
    return _RUN_USAGE_ADAPTER.validate_python(run.usage_json)


def _successful_run_completion(run: AgentRun) -> tuple[RunOutcome, dict[str, Any] | None]:
    if run.trigger != RUN_TRIGGER_SCHEDULED:
        return RUN_OUTCOME_SUCCESS, None
    contract = completion_contract_from_run_metadata(run.metadata_json)
    if contract is None or not contract.required:
        return RUN_OUTCOME_SUCCESS, None
    report = (run.metadata_json or {}).get(COMPLETION_REPORT_KEY)
    if report is None:
        return RUN_OUTCOME_GATE_FAILED, {"error_code": "missing_completion_report"}
    if report.get("status") == "pass":
        return RUN_OUTCOME_SUCCESS, report
    return RUN_OUTCOME_GATE_FAILED, report


def _mark_background_output_unread(
    run: AgentRun,
    conversation: Conversation,
    *,
    persisted_messages_count: int,
) -> None:
    if run.trigger in {RUN_TRIGGER_SCHEDULED, RUN_TRIGGER_EVENT} and persisted_messages_count > 0:
        conversation.unread = True


def _usage_invocation_id(usage_events: Sequence[AIUsageEventData]) -> str | None:
    return (usage_events[0].details or {}).get("invocation_id") if usage_events else None


async def _record_usage_events(db: AsyncSession, usage_events: Sequence[AIUsageEventData]) -> None:
    for event in usage_events:
        await record_ai_usage_in_transaction(db, event)


def _mark_persisted_invocation(run: AgentRun, usage_events: Sequence[AIUsageEventData]) -> None:
    invocation_id = _usage_invocation_id(usage_events) or run.owner_instance_id
    if invocation_id is not None:
        run.metadata_json = {
            **(run.metadata_json or {}),
            TRANSCRIPT_INVOCATION_KEY: str(invocation_id),
        }
