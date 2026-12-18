# apps/api/services/agents/runtime/execute/finalize.py

"""Persist terminal execute_run outcomes and emit terminal events."""

import logging
from collections.abc import Mapping, Sequence
from contextlib import suppress
from typing import Any
from uuid import UUID

from pydantic_ai import DeferredToolRequests, DeferredToolResults
from pydantic_ai.messages import ModelMessage
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import (
    get_ai_usage_async_db_session_factory,
    get_async_db_session_factory,
    set_session_tenant_context,
)
from models.agent_run import AgentRun
from models.conversation import Conversation
from services.agent_runs.build_family_recovery_evidence import RECOVERY_ERROR_CODE
from services.agent_runs.domain import (
    RUN_STATUS_AWAITING_APPROVAL,
    RUN_STATUS_COMPLETED,
    RUN_STATUS_FAILED,
)
from services.agent_runs.get_approval_state import get_agent_run_approval_state
from services.agents.runtime.approval_events import (
    approval_events_for_projection,
    build_deferred_tool_result_metadata,
    emit_deferred_tool_resume_events,
)
from services.agents.runtime.checkpoint_messages import MessageCheckpoint
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.dispatch import record_policy_approval_request_audit_events
from services.agents.runtime.execution_control import ExecutionInterruptedError, InterruptionReason
from services.agents.runtime.interrupted_history import InterruptedHistory
from services.agents.runtime.persist_interrupted_messages import (
    InterruptedHistoryRetryRequiredError,
)
from services.agents.runtime.run_persistence import (
    persist_cancelled_run,
    persist_failed_run,
    persist_successful_run,
    persist_suspended_run,
)
from services.agents.runtime.sinks import EventSink
from services.agents.runtime.stream_protocol import DoneEvent, ErrorEvent, RunStatusEvent
from services.ai_usage.agent_run_accounting import AgentRunMeteringContext
from services.ai_usage.domain import AIUsageEventData
from services.ai_usage.record_in_transaction import record_ai_usage_in_transaction

from .errors import public_run_error
from .types import ExecuteRunResult

CANCEL_FINALIZE_TIMEOUT = 3.0
# The normal save grows with the history; a stop still cancels it at once.
FINALIZE_TIMEOUT = 30.0
logger = logging.getLogger(__name__)


async def finalize_terminal_run(
    db: AsyncSession,
    *,
    event_sink: EventSink,
    conversation: Conversation,
    run: AgentRun,
    terminal_result: Any,
    approval_requests: DeferredToolRequests | None,
    client_message_id: str | None,
    history: Sequence[ModelMessage],
    deferred_tool_results: DeferredToolResults | None,
    deps: RuntimeDeps,
    skip_initial_user_prompt: bool = False,
    live_deferred_result_ids: Sequence[str] | set[str] = (),
    eager_tool_return_ids: set[str] | None = None,
    usage_events: Sequence[AIUsageEventData] = (),
    checkpoint: MessageCheckpoint | None = None,
) -> ExecuteRunResult:
    if deferred_tool_results is not None:
        await emit_deferred_tool_resume_events(
            event_sink,
            message_history=history,
            new_messages=terminal_result.new_messages(),
            deferred_tool_results=deferred_tool_results,
            already_emitted_tool_call_ids=live_deferred_result_ids,
        )

    if approval_requests is not None:
        return await finalize_suspended_run(
            db,
            event_sink=event_sink,
            conversation=conversation,
            run=run,
            terminal_result=terminal_result,
            deferred_tool_requests=approval_requests,
            client_message_id=client_message_id,
            deps=deps,
            skip_initial_user_prompt=skip_initial_user_prompt,
            eager_tool_return_ids=eager_tool_return_ids,
            usage_events=usage_events,
            checkpoint=checkpoint,
        )

    return await finalize_successful_run(
        db,
        event_sink=event_sink,
        conversation=conversation,
        run=run,
        terminal_result=terminal_result,
        client_message_id=client_message_id,
        history=history,
        deferred_tool_results=deferred_tool_results,
        skip_initial_user_prompt=skip_initial_user_prompt,
        eager_tool_return_ids=eager_tool_return_ids,
        usage_events=usage_events,
        checkpoint=checkpoint,
    )


async def finalize_suspended_run(
    db: AsyncSession,
    *,
    event_sink: EventSink,
    conversation: Conversation,
    run: AgentRun,
    terminal_result: Any,
    deferred_tool_requests: DeferredToolRequests,
    client_message_id: str | None,
    deps: RuntimeDeps,
    skip_initial_user_prompt: bool = False,
    eager_tool_return_ids: set[str] | None = None,
    usage_events: Sequence[AIUsageEventData] = (),
    checkpoint: MessageCheckpoint | None = None,
) -> ExecuteRunResult:
    await record_policy_approval_request_audit_events(
        deps=deps,
        deferred_tool_requests=deferred_tool_requests,
    )
    suspended_run, new_message_count, deferred_tool_requests = await persist_suspended_run(
        db,
        conversation_id=conversation.id,
        run_id=run.id,
        terminal_result=terminal_result,
        deferred_tool_requests=deferred_tool_requests,
        client_message_id=client_message_id,
        skip_initial_user_prompt=skip_initial_user_prompt,
        eager_tool_return_ids=eager_tool_return_ids,
        usage_events=usage_events,
        checkpoint=checkpoint,
    )
    if suspended_run.status != RUN_STATUS_AWAITING_APPROVAL or deferred_tool_requests is None:
        deferred_tool_requests = None
    elif suspended_run.parent_run_id is None:
        # The suspension is committed, so announcing it may fail but never changes the verdict.
        try:
            projection = await get_agent_run_approval_state(
                db, actor=deps.user, workspace=deps.workspace, run_id=suspended_run.id
            )
            for event in approval_events_for_projection(projection):
                await event_sink.emit(event)
        except Exception:
            logger.warning(
                "Saved approval request could not be announced",
                exc_info=True,
                extra={"agent_run_id": str(suspended_run.id)},
            )
    await emit_final_events(event_sink, suspended_run)
    return ExecuteRunResult(
        run=suspended_run,
        output=deferred_tool_requests,
        new_message_count=new_message_count,
    )


async def finalize_successful_run(
    db: AsyncSession,
    *,
    event_sink: EventSink,
    conversation: Conversation,
    run: AgentRun,
    terminal_result: Any,
    client_message_id: str | None,
    history: Sequence[ModelMessage],
    deferred_tool_results: DeferredToolResults | None,
    skip_initial_user_prompt: bool = False,
    eager_tool_return_ids: set[str] | None = None,
    usage_events: Sequence[AIUsageEventData] = (),
    checkpoint: MessageCheckpoint | None = None,
) -> ExecuteRunResult:
    tool_approval_metadata_by_call_id = (
        build_deferred_tool_result_metadata(
            message_history=history,
            new_messages=terminal_result.new_messages(),
            deferred_tool_results=deferred_tool_results,
        )
        if deferred_tool_results is not None
        else None
    )

    final_run, new_message_count = await persist_successful_run(
        db,
        conversation_id=conversation.id,
        run_id=run.id,
        terminal_result=terminal_result,
        client_message_id=client_message_id,
        tool_approval_metadata_by_call_id=tool_approval_metadata_by_call_id,
        skip_initial_user_prompt=skip_initial_user_prompt,
        eager_tool_return_ids=eager_tool_return_ids,
        usage_events=usage_events,
        checkpoint=checkpoint,
    )
    await emit_final_events(event_sink, final_run)

    return ExecuteRunResult(
        run=final_run,
        output=(
            terminal_result.output
            if final_run.status == RUN_STATUS_COMPLETED
            and (
                not usage_events
                or final_run.owner_instance_id is None
                or final_run.owner_instance_id
                == (usage_events[0].details or {}).get("invocation_id")
            )
            else None
        ),
        new_message_count=new_message_count,
    )


async def emit_failure_events(
    db: AsyncSession,
    *,
    event_sink: EventSink,
    started: bool,
    run_id: UUID,
    exc: Exception,
    metering: AgentRunMeteringContext | None = None,
    owner_instance_id: str | None = None,
    workspace_id: UUID | None = None,
    user_id: UUID | None = None,
    interrupted_history: InterruptedHistory | None = None,
    history_wait: float = 1.0,
    failure: Mapping[str, object] | None = None,
) -> AgentRun | None:
    public_error = public_run_error(exc, run_id=run_id)
    await db.rollback()
    if started:
        if workspace_id is None or user_id is None:
            raise RuntimeError("Failure settlement requires the run's tenant context")
        for attempt_wait in (history_wait, 0.0):
            try:
                async with get_async_db_session_factory()() as settlement_db:
                    await set_session_tenant_context(
                        settlement_db, workspace_id=workspace_id, user_id=user_id
                    )
                    failed_run = await persist_failed_run(
                        settlement_db,
                        run_id=run_id,
                        error_code=public_error.code,
                        error_message=public_error.message,
                        completion_json=public_error.completion_json,
                        metering=metering,
                        owner_instance_id=owner_instance_id,
                        interrupted_history=interrupted_history,
                        history_wait=attempt_wait,
                        failure=failure,
                    )
                break
            except InterruptedHistoryRetryRequiredError:
                if attempt_wait == 0:
                    raise
        if failed_run is not None:
            if failed_run.status != RUN_STATUS_FAILED or failed_run.error_code not in {
                public_error.code,
                RECOVERY_ERROR_CODE,
            }:
                logger.warning(
                    "Agent run error left its saved outcome unchanged",
                    extra={
                        "agent_run_id": str(run_id),
                        "run_status": failed_run.status,
                        **(failure or {}),
                    },
                )
            await emit_final_events(event_sink, failed_run)
            return failed_run
    else:
        # The run has no row to settle, so the caller logs the failure.
        await event_sink.emit(
            ErrorEvent(code=public_error.code, message=public_error.message),
        )
    await event_sink.emit(DoneEvent(status=RUN_STATUS_FAILED))
    return None


async def finalize_cancelled_run(
    *,
    event_sink: EventSink,
    run_id: UUID,
    workspace_id: UUID,
    user_id: UUID,
    metering: AgentRunMeteringContext | None = None,
    owner_instance_id: str | None = None,
    interrupted_history: InterruptedHistory | None = None,
    history_wait: float = 1.0,
) -> None:
    """Settles cancellation using an isolated persistence session."""
    for attempt_wait in (history_wait, 0.0):
        try:
            cancelled_run = await persist_cancelled_run(
                run_id,
                workspace_id=workspace_id,
                user_id=user_id,
                metering=metering,
                owner_instance_id=owner_instance_id,
                interrupted_history=interrupted_history,
                history_wait=attempt_wait,
            )
            break
        except InterruptedHistoryRetryRequiredError:
            if attempt_wait == 0:
                raise
    if cancelled_run is None:
        raise RuntimeError("Cancellation settlement did not complete")
    with suppress(Exception):
        await emit_final_events(event_sink, cancelled_run)


async def emit_final_events(event_sink: EventSink, run: AgentRun) -> None:
    """Projects final events from the committed run verdict."""
    await event_sink.emit(RunStatusEvent(status=run.status))
    if run.status == RUN_STATUS_FAILED:
        await event_sink.emit(
            ErrorEvent(
                code=run.error_code or RUN_STATUS_FAILED,
                message=run.error_message or "Agent run failed",
            )
        )
    await event_sink.emit(DoneEvent(status=run.status))


async def finalize_interrupted_usage(events: Sequence[AIUsageEventData]) -> None:
    """Settles shutdown usage without changing the run's lifecycle verdict."""
    owner = events[0]
    async with get_ai_usage_async_db_session_factory()() as db:
        await set_session_tenant_context(db, workspace_id=owner.workspace_id, user_id=owner.user_id)
        for event in events:
            await record_ai_usage_in_transaction(db, event)
        await db.commit()


async def finalize_stopped_run(
    *,
    event_sink: EventSink,
    run_id: UUID,
    workspace_id: UUID,
    user_id: UUID,
    reason: InterruptionReason,
    owner_instance_id: str | None,
    metering: AgentRunMeteringContext | None = None,
    interrupted_history: InterruptedHistory | None = None,
    history_wait: float = 1.0,
    failure: Mapping[str, object] | None = None,
) -> None:
    """Settles an interrupted invocation in its own tenant session."""
    error = public_run_error(ExecutionInterruptedError(reason), run_id=run_id)
    for attempt_wait in (history_wait, 0.0):
        try:
            async with get_async_db_session_factory()() as db:
                await set_session_tenant_context(db, workspace_id=workspace_id, user_id=user_id)
                run = await persist_failed_run(
                    db,
                    run_id=run_id,
                    error_code=error.code,
                    error_message=error.message,
                    metering=metering,
                    owner_instance_id=owner_instance_id,
                    interrupted_history=interrupted_history,
                    history_wait=attempt_wait,
                    failure=failure,
                )
                if run is not None:
                    await emit_final_events(event_sink, run)
            return
        except InterruptedHistoryRetryRequiredError:
            if attempt_wait == 0:
                raise
