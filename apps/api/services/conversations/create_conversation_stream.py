# apps/api/services/conversations/create_conversation_stream.py

"""Create a conversation and stream its first interactive turn."""

import asyncio
import logging
from collections.abc import Sequence
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import (
    get_async_db_session_factory,
    set_session_tenant_context,
)
from models.agent import Agent
from models.conversation import CONVERSATION_SOURCE_DIRECT, Conversation
from models.user import User
from models.workspace import Workspace
from services.agent_runs import create_agent_run
from services.agent_runs.claim_execution import claim_agent_run_execution
from services.agent_runs.domain import RUN_TRIGGER_INTERACTIVE
from services.agents.runtime import streaming as runtime_streaming
from services.agents.runtime.events import (
    STREAM_PROTOCOL_VERSION,
    STREAM_VERSION_HEADER,
)
from services.agents.runtime.execution_control import ExecutionControl, execution_control_for_run
from services.agents.runtime.run_manager import run_task_registry
from services.agents.runtime.sinks import StreamSink
from services.agents.runtime.stream_protocol import (
    ConversationCreatedEvent,
    RunStatusEvent,
    StreamEventPayload,
)
from services.agents.runtime.worker import run_turn_worker
from services.conversations.get_conversation import get_conversation
from services.conversations.naming import (
    ConversationTitle,
    fallback_conversation_title,
    run_conversation_title_worker,
)
from services.conversations.prune_failed import prune_failed_empty_conversation_for_run
from services.conversations.schemas import ConversationCreateRequest
from services.conversations.utils import (
    build_interactive_run_metadata,
    default_conversation_visibility,
    get_assignable_agent_for_workspace,
)
from services.files import create_conversation_file_references, resolve_chat_attachments
from services.integrations.context import (
    resolve_default_context_targets,
    set_active_context_selection,
)
from services.integrations.context.schemas import ActiveContextTargets

_drain_sse_sink = runtime_streaming.drain_sse_sink
logger = logging.getLogger(__name__)

TITLE_UPDATE_STREAM_WAIT_SECONDS = 2.0
_background_title_tasks: set[asyncio.Task[None]] = set()


async def create_conversation_stream(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    payload: ConversationCreateRequest,
    request: Request | None = None,
) -> StreamingResponse:
    """Create a conversation, create its first run, and return an SSE response."""
    agent = await get_assignable_agent_for_workspace(
        db,
        workspace=workspace,
        agent_id=payload.agent_id,
    )
    agent_id = agent.id
    agent_slug = agent.slug
    files = await resolve_chat_attachments(
        db,
        workspace=workspace,
        agent=agent,
        file_ids=payload.attachments,
    )
    attachment_file_ids = [file.id for file in files]
    # Close the read-only validation transaction before the external naming call.
    await db.commit()

    title = ConversationTitle(
        title=fallback_conversation_title(payload.user_prompt),
        source="fallback",
        model_name=None,
    )

    conversation = Conversation(
        user_id=actor.id,
        workspace_id=workspace.id,
        created_by=actor.id,
        source=CONVERSATION_SOURCE_DIRECT,
        title=title.title,
        active_agent_id=agent_id,
        agent_slug=agent_slug,
        metadata_json=_title_metadata(title),
        **default_conversation_visibility(workspace, shared_by_user_id=actor.id),
    )
    db.add(conversation)
    await db.flush()
    await _apply_initial_active_context(
        db,
        request=request,
        actor=actor,
        workspace=workspace,
        agent=agent,
        conversation_id=conversation.id,
        requested=payload.active_context,
    )
    await create_conversation_file_references(
        db,
        workspace_id=workspace.id,
        conversation_id=conversation.id,
        file_ids=attachment_file_ids,
        created_by_user_id=actor.id,
    )

    run = await create_agent_run(
        db,
        conversation_id=conversation.id,
        agent_id=agent_id,
        workspace_id=workspace.id,
        user_id=actor.id,
        trigger=RUN_TRIGGER_INTERACTIVE,
        metadata=build_interactive_run_metadata(
            client_message_id=payload.client_message_id,
            request=request,
            attachment_file_ids=attachment_file_ids,
        ),
    )
    owner_instance_id = str(uuid4())
    await claim_agent_run_execution(db, run, owner_instance_id=owner_instance_id)
    await db.commit()

    execution_control = execution_control_for_run(run)
    sink = StreamSink(run_id=run.id, conversation_id=conversation.id)
    read_model = await get_conversation(
        db, actor=actor, workspace=workspace, conversation_id=conversation.id
    )
    # Close membership reads before background execution starts.
    await db.commit()
    await sink.emit(ConversationCreatedEvent(conversation=read_model))
    await sink.emit(RunStatusEvent(status=run.status))
    run_task_registry.spawn(
        run.id,
        _run_initial_conversation_worker(
            owner_instance_id=owner_instance_id,
            execution_control=execution_control,
            run_id=run.id,
            conversation_id=conversation.id,
            workspace_id=workspace.id,
            actor_id=actor.id,
            user_prompt=payload.user_prompt,
            attachment_file_ids=attachment_file_ids,
            fallback_title=title.title,
            sink=sink,
            client_message_id=payload.client_message_id,
        ),
        sink=sink,
        execution_control=execution_control,
    )

    return StreamingResponse(
        _drain_sse_sink(sink),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            STREAM_VERSION_HEADER: STREAM_PROTOCOL_VERSION,
            "X-Accel-Buffering": "no",
        },
    )


async def _apply_initial_active_context(
    db: AsyncSession,
    *,
    request: Request | None,
    actor: User,
    workspace: Workspace,
    agent: Agent,
    conversation_id: UUID,
    requested: ActiveContextTargets | None,
) -> None:
    """Applies the requested selection, or the default for this agent and actor when none was sent.

    An explicit empty selection means none, so the default doesn't apply.
    """
    targets = requested
    audit_source: Literal["agent_default", "member_default", "workspace_default"] | None = None
    if targets is None:
        default = await resolve_default_context_targets(
            db, actor=actor, workspace=workspace, agent=agent
        )
        targets = default.targets
        audit_source = f"{default.source}_default"
    if not targets.targets:
        return
    await set_active_context_selection(
        db,
        request=request,
        actor=actor,
        workspace=workspace,
        conversation_id=conversation_id,
        targets=targets,
        audit_source=audit_source,
    )


async def _run_initial_conversation_worker(
    *,
    run_id: UUID,
    conversation_id: UUID,
    workspace_id: UUID,
    actor_id: UUID,
    user_prompt: str,
    attachment_file_ids: Sequence[UUID],
    fallback_title: str,
    sink: StreamSink,
    client_message_id: str | None,
    owner_instance_id: str | None = None,
    execution_control: ExecutionControl | None = None,
) -> None:
    title_task = _spawn_title_task(
        run_conversation_title_worker(
            conversation_id=conversation_id,
            workspace_id=workspace_id,
            user_id=actor_id,
            user_prompt=user_prompt,
            fallback_title=fallback_title,
            sink=sink,
        ),
        name=f"conversation-title:{conversation_id}",
    )
    title_update_sink = _CloseAfterTitleTaskSink(
        sink,
        title_task,
        wait_timeout_seconds=TITLE_UPDATE_STREAM_WAIT_SECONDS,
    )
    await run_turn_worker(
        run_id=run_id,
        conversation_id=conversation_id,
        workspace_id=workspace_id,
        user_id=actor_id,
        user_prompt=user_prompt,
        attachment_file_ids=attachment_file_ids,
        sink=title_update_sink,
        owner_instance_id=owner_instance_id,
        execution_control=execution_control,
        client_message_id=client_message_id,
    )
    await _prune_failed_initial_conversation(
        run_id=run_id,
        conversation_id=conversation_id,
        workspace_id=workspace_id,
        actor_id=actor_id,
    )


async def _prune_failed_initial_conversation(
    *,
    run_id: UUID,
    conversation_id: UUID,
    workspace_id: UUID,
    actor_id: UUID,
) -> None:
    session_factory = get_async_db_session_factory()
    session = session_factory()
    try:
        await set_session_tenant_context(
            session,
            workspace_id=workspace_id,
            user_id=actor_id,
        )
        await prune_failed_empty_conversation_for_run(
            session,
            conversation_id=conversation_id,
            run_id=run_id,
            deleted_by_user_id=actor_id,
        )
        await session.commit()
    except Exception:
        await session.rollback()
        logger.warning(
            "Failed to prune empty initial conversation",
            exc_info=True,
            extra={"run_id": str(run_id), "conversation_id": str(conversation_id)},
        )
    finally:
        await session.close()


def _spawn_title_task(coro, *, name: str) -> asyncio.Task[None]:
    task = asyncio.create_task(coro, name=name)
    _background_title_tasks.add(task)
    task.add_done_callback(_background_title_tasks.discard)
    return task


class _CloseAfterTitleTaskSink:
    """Forward terminal events immediately, then briefly keep the stream open for title updates."""

    def __init__(
        self,
        delegate: StreamSink,
        pending_task: asyncio.Task[None],
        *,
        wait_timeout_seconds: float,
    ):
        self._delegate = delegate
        self._pending_task = pending_task
        self._wait_timeout_seconds = wait_timeout_seconds
        self._waited = False

    async def emit(
        self,
        payload: StreamEventPayload,
    ) -> None:
        await self._delegate.emit(payload)

    async def close(self) -> None:
        await self._wait_for_pending_task()
        await self._delegate.close()

    async def _wait_for_pending_task(self) -> None:
        if self._waited:
            return
        self._waited = True
        try:
            await asyncio.wait_for(
                asyncio.shield(self._pending_task),
                timeout=self._wait_timeout_seconds,
            )
        except TimeoutError:
            logger.warning("Timed out waiting for conversation title update before closing stream")
        except Exception:
            logger.warning("Conversation title task failed before stream close", exc_info=True)


def _title_metadata(title: ConversationTitle) -> dict[str, object]:
    title_metadata: dict[str, object] = {"source": title.source}
    if title.model_name:
        title_metadata["model"] = title.model_name
    return {"title": title_metadata}
