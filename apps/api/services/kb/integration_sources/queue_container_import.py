# apps/api/services/kb/integration_sources/queue_container_import.py

"""Queue the import of every source in one integration container."""

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.audit_events import AuditAction, AuditResourceType
from services.audit_events.workspace_events import record_workspace_audit_event
from services.jobs.enqueue_job import enqueue_job
from services.kb.documents.utils import require_kb_write_access
from services.kb.integration_sources.authorize import authorize_integration_knowledge_source
from services.kb.integration_sources.domain import KB_IMPORT_CONTAINER_JOB_KIND
from services.kb.integration_sources.utils import require_browsable_source
from services.kb.schemas import (
    KBIntegrationContainerImportJob,
    KBIntegrationContainerImportQueued,
    KBIntegrationContainerImportRequest,
)


async def queue_integration_container_import(
    db: AsyncSession,
    *,
    request: Request,
    actor: User,
    workspace: Workspace,
    membership: WorkspaceMembership,
    payload: KBIntegrationContainerImportRequest,
) -> KBIntegrationContainerImportQueued:
    """Queues one background import of a container from an actor-owned integration resource."""
    require_kb_write_access(membership)
    authorized = await authorize_integration_knowledge_source(
        db,
        integration_resource_id=payload.integration_resource_id,
        actor=actor,
        workspace=workspace,
    )
    require_browsable_source(authorized)
    job = await enqueue_job(
        db,
        kind=KB_IMPORT_CONTAINER_JOB_KIND,
        workspace_id=workspace.id,
        subject_type="integration_resource",
        subject_id=authorized.resource.id,
        payload=KBIntegrationContainerImportJob(
            **payload.model_dump(), membership_id=membership.id
        ).model_dump(mode="json"),
        initiated_by_user_id=actor.id,
    )
    await record_workspace_audit_event(
        db,
        request=request,
        workspace_id=workspace.id,
        action=AuditAction.EXECUTE,
        resource_type=AuditResourceType.INTEGRATION_RESOURCE,
        resource_id=authorized.resource.id,
        actor=actor,
        details={
            "operation": "kb_container_import",
            "provider_key": authorized.connection.provider_key,
            "recursive": payload.recursive,
            "is_private": payload.is_private,
            "job_id": str(job.id),
        },
    )
    return KBIntegrationContainerImportQueued(job_id=job.id)
