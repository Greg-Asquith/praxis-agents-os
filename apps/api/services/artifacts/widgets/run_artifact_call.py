# apps/api/services/artifacts/widgets/run_artifact_call.py

"""Makes one tool call for a widget or an Artifact as an agent run with no language model.

Implements "Artifact runs" in docs/architecture/artifacts-that-use-tools.md.
"""

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4
from weakref import WeakValueDictionary

from pydantic_ai.messages import BaseToolReturnPart, ModelRequest, RetryPromptPart
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_async_db_session_factory, set_session_tenant_context
from models.agent_run import AgentRun
from models.conversation import CONVERSATION_SOURCE_ARTIFACT, Conversation
from services.agent_runs.claim_execution import claim_agent_run_execution
from services.agent_runs.create import create_agent_run
from services.agent_runs.domain import (
    RUN_STATUS_AWAITING_APPROVAL,
    RUN_STATUS_CANCELLED,
    RUN_TRIGGER_ARTIFACT,
)
from services.agent_runs.settle_run_family import settle_run_family
from services.agents.runtime.artifact_call import ARTIFACT_CALL_KEY, ArtifactCall
from services.agents.runtime.dispatch import ARTIFACT_RESULT_TOO_LARGE
from services.agents.runtime.execution_control import execution_control_for_run
from services.agents.runtime.heartbeat import agent_run_owner_instance_id
from services.agents.runtime.persistence import load_message_history
from services.agents.runtime.run_manager import run_task_registry
from services.agents.runtime.sinks import NullSink
from services.agents.runtime.untrusted import unwrap_untrusted_content
from services.integrations.account_reads.domain import (
    AccountReadFailedError,
    AccountReadRefusedError,
    AuthorizedRunRead,
)

logger = logging.getLogger(__name__)

# One person's Artifact runs under way at once. The rest wait their turn.
ARTIFACT_RUNS_PER_PERSON = 2
ARTIFACT_CALL_TIMEOUT_SECONDS = 60.0

# The API runs as one instance. An entry lasts while a call holds or waits for its semaphore.
_turns: WeakValueDictionary[tuple[UUID, UUID], asyncio.Semaphore] = WeakValueDictionary()


async def run_artifact_call(read: AuthorizedRunRead, *, args: Mapping[str, Any]) -> Any:
    """Returns the tool's result as plain JSON values.

    Uses sessions of its own, so the caller's transaction is left as it is.

    Raises:
        AccountReadRefusedError: When the tool asked for approval, which a read never waits for.
        AccountReadFailedError: When the call was refused, failed, or took too long.
    """
    reader = read.reader
    person = (reader.workspace.id, reader.user.id)
    turn = _turns.get(person)
    if turn is None:
        turn = _turns[person] = asyncio.Semaphore(ARTIFACT_RUNS_PER_PERSON)
    try:
        async with asyncio.timeout(ARTIFACT_CALL_TIMEOUT_SECONDS), turn:
            started = await _start(read, args=args)
            try:
                # Shielded, so the timeout stops the run through its own cancel path.
                await asyncio.shield(started.task)
            except asyncio.CancelledError:
                run_task_registry.cancel(started.run_id)
                raise
            except Exception:
                # The run's row says how it ended.
                logger.exception(
                    "Artifact run stopped early", extra={"run_id": str(started.run_id)}
                )
    except TimeoutError as exc:
        raise AccountReadFailedError("timed_out", "The read took too long.") from exc
    async with get_async_db_session_factory()() as db:
        await set_session_tenant_context(db, workspace_id=person[0], user_id=person[1])
        return await _result(db, started)


@dataclass(frozen=True)
class _StartedRun:
    run_id: UUID
    conversation_id: UUID
    tool_call_id: str
    task: asyncio.Task[Any]


async def _start(read: AuthorizedRunRead, *, args: Mapping[str, Any]) -> _StartedRun:
    """Saves the hidden conversation and its run, then hands the run to the run queue."""
    # The worker imports the conversation services, which import this package.
    from services.agents.runtime.worker import run_turn_worker

    reader, tool = read.reader, read.definition
    call = ArtifactCall(
        artifact_id=str(reader.artifact_id) if reader.artifact_id else None,
        version_id=str(reader.version_id) if reader.version_id else None,
        key=reader.source_key,
        tool_name=tool.name,
        args=dict(args),
        tool_call_id=f"artifact-{uuid4().hex}",
    )
    owner_instance_id = agent_run_owner_instance_id()
    async with get_async_db_session_factory()() as db:
        await set_session_tenant_context(
            db, workspace_id=reader.workspace.id, user_id=reader.user.id
        )
        conversation = Conversation(
            user_id=reader.user.id,
            workspace_id=reader.workspace.id,
            created_by=reader.user.id,
            title=tool.label or tool.name,
            source=CONVERSATION_SOURCE_ARTIFACT,
            active_agent_id=reader.agent_id,
        )
        db.add(conversation)
        await db.flush()
        run = await create_agent_run(
            db,
            conversation_id=conversation.id,
            agent_id=reader.agent_id,
            workspace_id=reader.workspace.id,
            user_id=reader.user.id,
            trigger=RUN_TRIGGER_ARTIFACT,
            metadata={ARTIFACT_CALL_KEY: call.model_dump(mode="json")},
        )
        await claim_agent_run_execution(db, run, owner_instance_id=owner_instance_id)
        await db.commit()
        run_id, conversation_id = run.id, conversation.id
        execution_control = execution_control_for_run(run)
    sink = NullSink(run_id=run_id, conversation_id=conversation_id)
    task = run_task_registry.spawn(
        run_id,
        run_turn_worker(
            owner_instance_id=owner_instance_id,
            execution_control=execution_control,
            run_id=run_id,
            conversation_id=conversation_id,
            workspace_id=reader.workspace.id,
            user_id=reader.user.id,
            user_prompt=f"Read {tool.label or tool.name}.",
            sink=sink,
        ),
        sink=sink,
        execution_control=execution_control,
    )
    return _StartedRun(run_id, conversation_id, call.tool_call_id, task)


async def _result(db: AsyncSession, started: _StartedRun) -> Any:
    """Reads how the call ended from the run's own record."""
    run = await db.get(AgentRun, started.run_id)
    if run is not None and run.status == RUN_STATUS_AWAITING_APPROVAL:
        # Nobody is asked, so the run must not stay open.
        await settle_run_family(db, run_id=run.id, status=RUN_STATUS_CANCELLED)
        await db.commit()
        raise AccountReadRefusedError("tool_off")
    for message in await load_message_history(db, conversation_id=started.conversation_id):
        for part in message.parts if isinstance(message, ModelRequest) else ():
            if (
                not isinstance(part, BaseToolReturnPart | RetryPromptPart)
                or part.tool_call_id != started.tool_call_id
            ):
                continue
            if isinstance(part, BaseToolReturnPart) and part.outcome == "success":
                return unwrap_untrusted_content(part.content)
            # The tool's own words, for the agent that declares the source and nobody else.
            detail = part.model_response_str()
            if ARTIFACT_RESULT_TOO_LARGE in detail:
                raise AccountReadFailedError(
                    "too_large", "Ask for fewer results or fields, or a shorter period."
                )
            asked_again = isinstance(part, RetryPromptPart) or part.outcome == "retried"
            raise AccountReadFailedError(
                "invalid_request" if asked_again else "provider_error", detail
            )
    logger.warning("Artifact run ended with no result", extra={"run_id": str(started.run_id)})
    raise AccountReadFailedError("provider_error", "This read failed. Try again later.")
