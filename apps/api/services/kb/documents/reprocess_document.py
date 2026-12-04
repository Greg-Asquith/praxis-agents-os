# apps/api/services/kb/documents/reprocess_document.py

"""Queue a knowledge document for fresh ingestion."""

from uuid import UUID, uuid4

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import ConflictError
from models.files import FileRevision
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.audit_events import AuditAction
from services.files.retry_revision_extraction import retry_revision_extraction
from services.jobs.enqueue_job import enqueue_job
from services.kb.documents.utils import (
    get_mutable_document,
    record_document_audit,
    require_kb_write_access,
    user_provenance,
)
from services.kb.domain import (
    KB_REFRESHABLE_SOURCE_TYPES,
    KB_SOURCE_UPLOAD,
    KB_STATUS_PENDING,
    KB_STATUS_PROCESSING,
    KB_SYNC_PENDING,
)
from services.kb.schemas import KBDocumentRead
from services.kb.utils import document_origin_ref
from services.kb.write_policy import enforce_kb_write_policy


async def reprocess_document(
    db: AsyncSession,
    *,
    request: Request,
    actor: User,
    workspace: Workspace,
    membership: WorkspaceMembership,
    document_id: UUID,
) -> KBDocumentRead:
    require_kb_write_access(membership)
    document = await get_mutable_document(
        db,
        workspace_id=workspace.id,
        user_id=actor.id,
        document_id=document_id,
    )
    if document.status in {KB_STATUS_PENDING, KB_STATUS_PROCESSING}:
        raise ConflictError(
            "Knowledge document processing is already in progress",
            conflicting_resource=str(document.id),
        )
    enforce_kb_write_policy(
        workspace_id=workspace.id,
        provenance=user_provenance(
            user_id=actor.id,
            source_type=document.source_type,
            origin_ref=document_origin_ref(document),
        ),
        title=document.title,
        content_md=document.content_md,
        is_private=document.is_private,
        existing=document,
    )
    document.source_version = uuid4()
    document.status = KB_STATUS_PENDING
    if document.source_type in KB_REFRESHABLE_SOURCE_TYPES:
        document.source_sync_status = KB_SYNC_PENDING
    document.processing_error = None
    document.processing_attempts = 0
    # Ingestion waits for an extraction queued here, as it does after an upload.
    extraction_retried = False
    if document.source_type == KB_SOURCE_UPLOAD and document.file_revision_id is not None:
        revision = await db.scalar(
            select(FileRevision).where(
                FileRevision.id == document.file_revision_id,
                FileRevision.workspace_id == workspace.id,
            )
        )
        if revision is not None:
            extraction_retried = await retry_revision_extraction(
                db, revision=revision, initiated_by_user_id=actor.id
            )
    await enqueue_job(
        db,
        kind="kb.ingest_document",
        workspace_id=workspace.id,
        subject_type="kb_document",
        subject_id=document.id,
        initiated_by_user_id=actor.id,
    )
    await db.flush()
    await record_document_audit(
        db,
        request=request,
        actor=actor,
        document=document,
        action=AuditAction.EXECUTE,
        details={
            "operation": "reprocess",
            "source_type": document.source_type,
            "extraction_retried": extraction_retried,
        },
    )
    await db.refresh(document)
    return KBDocumentRead.from_document(document)
