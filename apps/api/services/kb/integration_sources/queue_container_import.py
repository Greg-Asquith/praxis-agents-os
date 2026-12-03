# apps/api/services/kb/integration_sources/queue_container_import.py

"""Queue the import of every source in one integration container."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.kb import KBSyncedContainer
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.audit_events import AuditAction, AuditResourceType
from services.audit_events.workspace_events import record_workspace_audit_event
from services.jobs.enqueue_job import enqueue_job
from services.kb.documents.utils import require_kb_write_access
from services.kb.integration_sources.authorize import authorize_integration_knowledge_source
from services.kb.integration_sources.domain import (
    KB_IMPORT_CONTAINER_JOB_KIND,
    SYNCED_CONTAINER_READY,
)
from services.kb.integration_sources.import_container import MAX_SYNCED_CONTAINERS
from services.kb.integration_sources.utils import (
    container_reference_key,
    require_browsable_source,
)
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
    """Queues one background import of a container from an actor-owned integration resource.

    With `keep_in_sync`, the container is also remembered, so later checks add its new sources.
    """
    require_kb_write_access(membership)
    authorized = await authorize_integration_knowledge_source(
        db,
        integration_resource_id=payload.integration_resource_id,
        actor=actor,
        workspace=workspace,
    )
    require_browsable_source(authorized)
    synced_container_id = (
        await _keep_in_sync(db, actor=actor, workspace=workspace, payload=payload)
        if payload.keep_in_sync
        else None
    )
    job = await enqueue_job(
        db,
        kind=KB_IMPORT_CONTAINER_JOB_KIND,
        workspace_id=workspace.id,
        subject_type="integration_resource",
        subject_id=authorized.resource.id,
        payload=KBIntegrationContainerImportJob(
            **payload.model_dump(exclude={"keep_in_sync"}),
            membership_id=membership.id,
            synced_container_id=synced_container_id,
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
            "keep_in_sync": payload.keep_in_sync,
            "job_id": str(job.id),
        },
    )
    return KBIntegrationContainerImportQueued(job_id=job.id)


async def _keep_in_sync(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    payload: KBIntegrationContainerImportRequest,
) -> UUID:
    """Remembers the container for the actor, or updates how they already sync it."""
    mine = (
        KBSyncedContainer.workspace_id == workspace.id,
        KBSyncedContainer.created_by_user_id == actor.id,
        KBSyncedContainer.deleted.is_(False),
    )
    key = container_reference_key(payload.container)
    synced = await db.scalar(
        select(KBSyncedContainer).where(
            *mine,
            KBSyncedContainer.integration_resource_id == payload.integration_resource_id,
            KBSyncedContainer.container_key == key,
        )
    )
    if synced is None:
        count = await db.scalar(select(func.count()).select_from(KBSyncedContainer).where(*mine))
        if count >= MAX_SYNCED_CONTAINERS:
            raise AppValidationError(
                f"You can keep up to {MAX_SYNCED_CONTAINERS} folders in sync. Stop syncing one"
                " you no longer need, then try again.",
                field="keep_in_sync",
            )
        synced = KBSyncedContainer(
            workspace_id=workspace.id,
            integration_resource_id=payload.integration_resource_id,
            created_by_user_id=actor.id,
            container=payload.container,
            container_key=key,
            last_status=SYNCED_CONTAINER_READY,
        )
        db.add(synced)
    synced.title = payload.title
    synced.recursive = payload.recursive
    synced.is_private = payload.is_private
    # The import starts now, so the scan waits a full interval before its first check.
    synced.last_checked_at = datetime.now(UTC)
    await db.flush()
    return synced.id
