# apps/api/services/kb/synced_containers/queue_check.py

"""Queue a check of one synced container without waiting for the schedule."""

from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.audit_events import AuditAction, AuditResourceType
from services.audit_events.workspace_events import record_workspace_audit_event
from services.kb.documents.utils import require_kb_write_access
from services.kb.integration_sources.utils import queue_synced_container_check
from services.kb.schemas import KBIntegrationContainerImportQueued
from services.kb.synced_containers.utils import get_own_synced_container


async def queue_synced_container_check_now(
    db: AsyncSession,
    *,
    request: Request,
    actor: User,
    workspace: Workspace,
    membership: WorkspaceMembership,
    synced_container_id: UUID,
) -> KBIntegrationContainerImportQueued:
    """Queues one check of the actor's synced container, or returns the check already waiting."""
    require_kb_write_access(membership)
    container = await get_own_synced_container(
        db,
        workspace_id=workspace.id,
        user_id=actor.id,
        synced_container_id=synced_container_id,
    )
    job = await queue_synced_container_check(db, container)
    await record_workspace_audit_event(
        db,
        request=request,
        workspace_id=workspace.id,
        action=AuditAction.EXECUTE,
        resource_type=AuditResourceType.KB_SYNCED_CONTAINER,
        resource_id=container.id,
        actor=actor,
        details={"operation": "kb_synced_container_check", "job_id": str(job.id)},
    )
    return KBIntegrationContainerImportQueued(job_id=job.id)
