# apps/api/services/memories/embed_memory.py

"""Embed one pending agent-memory row."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.settings import settings
from models.agent_memories import AgentMemory
from services.ai_usage.domain import PURPOSE_EMBEDDING_MEMORY_WRITE
from services.audit_events.enums import (
    AuditAction,
    AuditActorType,
    AuditResourceType,
)
from services.audit_events.operations import safe_record_operation_audit_event
from services.embeddings import embed_texts
from services.memories.domain import MEMORY_STATUS_ACTIVE
from services.memories.utils import find_near_duplicate, memory_text


async def embed_memory(db: AsyncSession, *, memory_id: UUID) -> None:
    """Embed one pending row and audit unresolved job-time near duplicates."""
    memory = await _pending_memory(db, memory_id)
    if memory is None:
        return
    text = memory_text(title=memory.title, content_md=memory.content_md)
    # Ends the read transaction, so no connection or row lock waits on the provider.
    await db.commit()
    embedded = await embed_texts(
        db,
        [text],
        workspace_id=memory.workspace_id,
        purpose=PURPOSE_EMBEDDING_MEMORY_WRITE,
        agent_id=memory.agent_id,
        user_id=memory.user_id or memory.created_by_user_id,
    )
    memory = await _pending_memory(db, memory_id, lock=True)
    if memory is None or memory_text(title=memory.title, content_md=memory.content_md) != text:
        # An edit made meanwhile embeds its own text or queues a job for it.
        return
    vector = embedded.vectors[0]
    nearest, similarity = await find_near_duplicate(
        db,
        workspace_id=memory.workspace_id,
        agent_id=memory.agent_id or UUID(int=0),
        user_id=memory.user_id or UUID(int=0),
        scope=memory.scope,
        vector=vector,
        embedding_provider=embedded.provider,
        embedding_model=embedded.model,
        embedding_dims=embedded.dimensions,
        exclude_ids=(memory.id,),
    )
    memory.embedding = vector
    memory.embedding_provider = embedded.provider
    memory.embedding_model = embedded.model
    memory.embedding_dims = embedded.dimensions
    await db.flush()
    if (
        nearest is not None
        and similarity is not None
        and similarity >= settings.MEMORY_DEDUP_SIMILARITY
    ):
        await safe_record_operation_audit_event(
            db,
            workspace_id=memory.workspace_id,
            action=AuditAction.UPDATE,
            resource_type=AuditResourceType.MEMORY,
            resource_id=memory.id,
            actor_type=AuditActorType.SERVICE,
            actor_display="memory.embed",
            requested_by_user_id=memory.created_by_user_id,
            details={
                "event": "job_time_near_duplicate",
                "existing_memory_id": str(nearest.id),
                "new_memory_id": str(memory.id),
                "similarity": similarity,
            },
        )


async def _pending_memory(
    db: AsyncSession, memory_id: UUID, *, lock: bool = False
) -> AgentMemory | None:
    """Returns the memory while it is active and still has no embedding."""
    statement = (
        select(AgentMemory)
        .where(
            AgentMemory.id == memory_id,
            AgentMemory.status == MEMORY_STATUS_ACTIVE,
            AgentMemory.embedding.is_(None),
        )
        .execution_options(populate_existing=True)
    )
    return await db.scalar(statement.with_for_update() if lock else statement)
