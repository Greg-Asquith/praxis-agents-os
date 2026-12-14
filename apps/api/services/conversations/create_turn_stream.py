# apps/api/services/conversations/create_turn_stream.py

"""Create and stream one interactive conversation turn."""

from uuid import UUID, uuid4

from fastapi import Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import ConflictError
from models.conversation import CONVERSATION_SOURCE_DELEGATED, CONVERSATION_STATUS_ACTIVE
from models.user import User
from models.workspace import Workspace
from services.agent_runs import create_agent_run, reap_abandoned_runs
from services.agent_runs.claim_execution import claim_agent_run_execution
from services.agent_runs.domain import RUN_TRIGGER_INTERACTIVE
from services.agents.runtime import streaming as runtime_streaming
from services.agents.runtime.events import (
    STREAM_PROTOCOL_VERSION,
    STREAM_VERSION_HEADER,
)
from services.agents.runtime.execution_control import execution_control_for_run
from services.agents.runtime.run_manager import run_task_registry
from services.agents.runtime.sinks import StreamSink
from services.agents.runtime.stream_protocol import RunStatusEvent
from services.agents.runtime.worker import run_turn_worker
from services.conversations.schemas import ConversationTurnCreateRequest
from services.conversations.utils import (
    build_interactive_run_metadata,
    get_active_run_for_conversation,
    get_assignable_agent_for_workspace,
    get_conversation_for_actor,
    get_message_by_client_message_id,
    lock_conversation_turn,
)
from services.files import create_conversation_file_references, resolve_chat_attachments

SSE_KEEPALIVE_FRAME = runtime_streaming.SSE_KEEPALIVE_FRAME
_drain_sse_sink = runtime_streaming.drain_sse_sink


async def create_conversation_turn_stream(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    conversation_id: UUID,
    payload: ConversationTurnCreateRequest,
    request: Request | None = None,
) -> StreamingResponse:
    """Create a durable run and return an SSE response for its live events."""
    conversation = await get_conversation_for_actor(
        db,
        actor=actor,
        workspace=workspace,
        conversation_id=conversation_id,
    )
    if conversation.source == CONVERSATION_SOURCE_DELEGATED:
        raise ConflictError(
            "Delegated agent transcripts are read-only",
            conflicting_resource="conversation",
            details={"conversation_id": str(conversation.id), "source": conversation.source},
        )

    if conversation.active_agent_id is None:
        raise ConflictError(
            "Conversation has no active agent",
            conflicting_resource="conversation",
            details={"conversation_id": str(conversation.id)},
        )

    await lock_conversation_turn(db, conversation_id=conversation.id)
    await reap_abandoned_runs(db, conversation_id=conversation.id)
    active_run = await get_active_run_for_conversation(db, conversation_id=conversation.id)
    if active_run is not None:
        raise ConflictError(
            "Conversation already has an active agent run",
            conflicting_resource="agent_run",
            details={
                "active_run_id": str(active_run.id),
                "active_run_status": active_run.status,
            },
        )

    if payload.client_message_id is not None:
        existing_message = await get_message_by_client_message_id(
            db,
            conversation_id=conversation.id,
            client_message_id=payload.client_message_id,
        )
        if existing_message is not None:
            metadata = existing_message.metadata_json or {}
            raise ConflictError(
                "Conversation already contains a message with this client_message_id",
                conflicting_resource="conversation_message",
                details={
                    "client_message_id": payload.client_message_id,
                    "existing_message_id": str(existing_message.id),
                    "existing_agent_run_id": metadata.get("agent_run_id"),
                    "existing_message_sequence": str(existing_message.sequence),
                },
            )

    attachment_file_ids: list[UUID] = []
    if payload.attachments:
        agent = await get_assignable_agent_for_workspace(
            db,
            workspace=workspace,
            agent_id=conversation.active_agent_id,
        )
        files = await resolve_chat_attachments(
            db,
            workspace=workspace,
            agent=agent,
            file_ids=payload.attachments,
            conversation_id=conversation.id,
        )
        attachment_file_ids = [file.id for file in files]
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
        agent_id=conversation.active_agent_id,
        workspace_id=workspace.id,
        user_id=actor.id,
        trigger=RUN_TRIGGER_INTERACTIVE,
        metadata=build_interactive_run_metadata(
            client_message_id=payload.client_message_id,
            request=request,
            attachment_file_ids=attachment_file_ids,
        ),
    )
    # Replying to an archived chat restores it.
    conversation.status = CONVERSATION_STATUS_ACTIVE
    owner_instance_id = str(uuid4())
    await claim_agent_run_execution(db, run, owner_instance_id=owner_instance_id)
    await db.commit()

    execution_control = execution_control_for_run(run)
    sink = StreamSink(run_id=run.id, conversation_id=conversation.id)
    await sink.emit(RunStatusEvent(status=run.status))
    run_task_registry.spawn(
        run.id,
        run_turn_worker(
            owner_instance_id=owner_instance_id,
            execution_control=execution_control,
            run_id=run.id,
            conversation_id=conversation.id,
            workspace_id=workspace.id,
            user_id=actor.id,
            user_prompt=payload.user_prompt,
            attachment_file_ids=attachment_file_ids,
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
