# apps/api/services/agents/runtime/worker.py

"""Detached worker wrapper for interactive agent turns."""

import logging
from collections.abc import Sequence
from uuid import UUID

from pydantic_ai import DeferredToolResults
from pydantic_ai.messages import ModelMessage, UserContent
from pydantic_ai.models import Model
from sqlalchemy import select

from core.database import (
    get_async_db_session_factory,
    set_session_tenant_context,
)
from core.exceptions.general import ConflictError
from models.agent import AgentScheduleRun
from models.agent_run import AgentRun
from services.agent_runs.domain import (
    RUN_STATUS_AWAITING_APPROVAL,
    RUN_STATUS_FAILED,
    RUN_STATUS_PENDING,
    RUN_STATUS_RUNNING,
)
from services.agent_runs.run_outcome_log import log_unsettled_failure
from services.agents.runtime.execute.setup import admitted_setup
from services.agents.runtime.execute_run import execute_run
from services.agents.runtime.execution_control import ExecutionControl
from services.agents.runtime.heartbeat import (
    agent_run_owner_instance_id,
)
from services.agents.runtime.run_persistence import restored_run_usage
from services.agents.runtime.sinks import EventSink, InvocationSink
from services.agents.runtime.stream_protocol import DoneEvent, ErrorEvent, RunStatusEvent

logger = logging.getLogger(__name__)


async def run_turn_worker(
    *,
    run_id: UUID,
    conversation_id: UUID,
    workspace_id: UUID,
    user_id: UUID,
    user_prompt: str | Sequence[UserContent],
    attachment_file_ids: Sequence[UUID] = (),
    sink: EventSink,
    client_message_id: str | None = None,
    model: Model | None = None,
    owner_instance_id: str | None = None,
    execution_control: ExecutionControl | None = None,
) -> None:
    """Run one interactive turn to completion with an independent DB session."""
    owner_instance_id = owner_instance_id or agent_run_owner_instance_id()
    session_factory = get_async_db_session_factory()
    session = session_factory()

    try:
        async with admitted_setup(session, control=execution_control, sink=sink):
            await set_session_tenant_context(
                session,
                workspace_id=workspace_id,
                user_id=user_id,
            )
        await execute_run(
            session,
            conversation_id=conversation_id,
            run_id=run_id,
            user_prompt=user_prompt,
            attachment_file_ids=attachment_file_ids,
            sink=sink,
            model=model,
            client_message_id=client_message_id,
            owner_instance_id=owner_instance_id,
            execution_control=execution_control,
            expected_status=RUN_STATUS_PENDING,
        )
    except Exception as exc:
        await session.rollback()
        log_unsettled_failure(
            logger,
            "Detached agent turn failed",
            exc,
            run_id=run_id,
            conversation_id=str(conversation_id),
            owner_instance_id=owner_instance_id,
        )
    finally:
        await session.close()
        await sink.close()


async def run_resume_worker(
    *,
    run_id: UUID,
    conversation_id: UUID,
    workspace_id: UUID,
    user_id: UUID,
    message_history: Sequence[ModelMessage] | None = None,
    deferred_tool_results: DeferredToolResults | None = None,
    sink: EventSink,
    model: Model | None = None,
    owner_instance_id: str | None = None,
    execution_control: ExecutionControl | None = None,
    expected_status: str = RUN_STATUS_AWAITING_APPROVAL,
) -> None:
    """Resume a suspended approval run with an independent DB session."""
    owner_instance_id = owner_instance_id or agent_run_owner_instance_id()
    session_factory = get_async_db_session_factory()
    session = session_factory()
    stream = InvocationSink(sink)
    failed = False

    try:
        async with admitted_setup(session, control=execution_control, sink=stream):
            await set_session_tenant_context(
                session,
                workspace_id=workspace_id,
                user_id=user_id,
            )
            run = await session.get(AgentRun, run_id)
            if run is None:
                raise ConflictError(
                    "Agent run no longer exists",
                    conflicting_resource="agent_run",
                    details={"run_id": str(run_id)},
                )
            if expected_status == RUN_STATUS_RUNNING:
                from services.agent_runs.claim_approval_continuation import (
                    claim_approval_continuation,
                )

                claimed = await claim_approval_continuation(
                    session, run_id=run_id, owner_instance_id=owner_instance_id
                )
                if claimed is None:
                    return
                message_history, deferred_tool_results = claimed
        await execute_run(
            session,
            conversation_id=conversation_id,
            run_id=run_id,
            user_prompt=None,
            sink=stream,
            model=model,
            owner_instance_id=owner_instance_id,
            execution_control=execution_control,
            expected_status=expected_status,
            message_history=message_history,
            deferred_tool_results=deferred_tool_results,
            usage=restored_run_usage(run),
        )
    except Exception as exc:
        failed = True
        await session.rollback()
        log_unsettled_failure(
            logger,
            "Detached agent resume failed",
            exc,
            run_id=run_id,
            conversation_id=str(conversation_id),
            owner_instance_id=owner_instance_id,
        )
    finally:
        await session.close()
        from services.agents.runtime.execute.bounded_finalisation import bounded_finalisation
        from services.agents.runtime.execute.finalize import CANCEL_FINALIZE_TIMEOUT

        if not stream.done_sent:
            await bounded_finalisation(
                _end_resume_stream(
                    stream, run_id, workspace_id=workspace_id, user_id=user_id, failed=failed
                ),
                max_wait=CANCEL_FINALIZE_TIMEOUT,
            )
        await bounded_finalisation(
            _finalize_linked_schedule_run(
                run_id,
                workspace_id=workspace_id,
                user_id=user_id,
            ),
            max_wait=CANCEL_FINALIZE_TIMEOUT,
        )
        await stream.close()


async def _end_resume_stream(
    sink: InvocationSink, run_id: UUID, *, workspace_id: UUID, user_id: UUID, failed: bool
) -> None:
    """Close a resume stream that ended without ``done`` from the saved run row."""
    from services.agents.runtime.execute.finalize import emit_final_events

    run: AgentRun | None = None
    try:
        async with get_async_db_session_factory()() as db:
            await set_session_tenant_context(db, workspace_id=workspace_id, user_id=user_id)
            run = await db.get(AgentRun, run_id)
    except Exception:
        logger.exception("Resumed agent run could not be read", extra={"run_id": str(run_id)})
    if run is not None and run.status not in {RUN_STATUS_PENDING, RUN_STATUS_RUNNING}:
        await emit_final_events(sink, run)
        return
    # Another invocation owns the run, or this one failed and the reaper settles it.
    status = run.status if run is not None else RUN_STATUS_FAILED
    await sink.emit(RunStatusEvent(status=status))
    if failed:
        error = ErrorEvent(
            code="agent_run_resume_failed",
            message="This approval couldn't continue. Refresh the conversation shortly to see where it stopped.",
        )
    else:
        error = ErrorEvent(
            code="agent_run_resume_already_handled",
            message="This approval is already being handled. Refresh the conversation.",
        )
    await sink.emit(error)
    await sink.emit(DoneEvent(status=status))


async def _finalize_linked_schedule_run(
    run_id: UUID,
    *,
    workspace_id: UUID,
    user_id: UUID,
) -> None:
    """Finalize a schedule run linked to a resumed generic run, if one exists."""
    from services.agent_schedules.finalize_schedule_run_execution import (
        finalize_schedule_run_execution,
    )

    session_factory = get_async_db_session_factory()
    async with session_factory() as db:
        await set_session_tenant_context(db, workspace_id=workspace_id, user_id=user_id)
        schedule_run_id: UUID | None = None
        try:
            run = await db.get(AgentRun, run_id)
            if run is None or run.deleted:
                return
            if run.status in {RUN_STATUS_PENDING, RUN_STATUS_RUNNING}:
                return

            schedule_run = await db.scalar(
                select(AgentScheduleRun).where(
                    AgentScheduleRun.agent_run_id == run_id,
                    AgentScheduleRun.deleted == False,  # noqa: E712
                )
            )
            if schedule_run is None:
                return

            schedule_run_id = schedule_run.id
            await finalize_schedule_run_execution(
                db,
                schedule_run_id=schedule_run.id,
                agent_run_id=run_id,
            )
            await db.commit()
        except ConflictError:
            await db.rollback()
            logger.warning(
                "Linked scheduled agent run could not be finalized yet",
                exc_info=True,
                extra={
                    "run_id": str(run_id),
                    "schedule_run_id": str(schedule_run_id) if schedule_run_id else None,
                },
            )
        except Exception:
            await db.rollback()
            logger.exception(
                "Linked scheduled agent run finalization failed",
                extra={
                    "run_id": str(run_id),
                    "schedule_run_id": str(schedule_run_id) if schedule_run_id else None,
                },
            )
