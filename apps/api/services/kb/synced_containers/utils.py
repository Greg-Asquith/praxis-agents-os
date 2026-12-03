# apps/api/services/kb/synced_containers/utils.py

"""Shared synced-container lookup helpers."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import NotFoundError
from models.kb import KBSyncedContainer


async def get_own_synced_container(
    db: AsyncSession,
    *,
    workspace_id: UUID,
    user_id: UUID,
    synced_container_id: UUID,
) -> KBSyncedContainer:
    """Returns one live synced container the user created, hiding everyone else's."""
    container = await db.scalar(
        select(KBSyncedContainer)
        .where(
            KBSyncedContainer.id == synced_container_id,
            KBSyncedContainer.workspace_id == workspace_id,
            KBSyncedContainer.created_by_user_id == user_id,
            KBSyncedContainer.deleted.is_(False),
        )
        .with_for_update()
    )
    if container is None:
        raise NotFoundError(
            "Synced folder not found",
            resource_type="kb_synced_container",
            resource_id=str(synced_container_id),
        )
    return container
