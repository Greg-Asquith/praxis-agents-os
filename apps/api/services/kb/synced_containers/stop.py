# apps/api/services/kb/synced_containers/stop.py

"""Stop keeping one container in sync with the Knowledge Base."""

from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User
from models.workspace import Workspace
from services.audit_events import AuditAction, AuditResourceType
from services.audit_events.workspace_events import record_workspace_audit_event
from services.kb.synced_containers.utils import get_own_synced_container


async def stop_synced_container(
    db: AsyncSession,
    *,
    request: Request,
    actor: User,
    workspace: Workspace,
    synced_container_id: UUID,
) -> None:
    """Ends the checks of one of the actor's synced containers and keeps every document."""
    container = await get_own_synced_container(
        db,
        workspace_id=workspace.id,
        user_id=actor.id,
        synced_container_id=synced_container_id,
    )
    container.soft_delete(deleted_by=actor.id, cascade=False)
    await db.flush()
    await record_workspace_audit_event(
        db,
        request=request,
        workspace_id=workspace.id,
        action=AuditAction.DELETE,
        resource_type=AuditResourceType.KB_SYNCED_CONTAINER,
        resource_id=container.id,
        actor=actor,
        details={
            "integration_resource_id": str(container.integration_resource_id),
            "recursive": container.recursive,
            "is_private": container.is_private,
        },
    )
