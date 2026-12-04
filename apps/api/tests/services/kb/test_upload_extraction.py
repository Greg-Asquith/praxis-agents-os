# apps/api/tests/services/kb/test_upload_extraction.py

"""How upload ingestion waits for, fails with, and retries the file's text extraction."""

import pytest
from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.files import FileRevision
from models.jobs import Job
from models.kb import KBDocument
from models.workspace import WorkspaceRole
from services.files.domain import ExtractionFailedError
from services.files.utils import private_ref_from_key
from services.jobs.domain import (
    JOB_STATUS_FAILED,
    JOB_STATUS_PENDING,
    JOB_STATUS_SUCCEEDED,
    JobDeferredError,
    JobFailedError,
)
from services.jobs.enqueue_job import enqueue_job
from services.kb import create_kb_document
from services.kb.documents import reprocess_document
from services.kb.ingest_document import ingest_kb_document
from services.storage.factory import get_storage_provider
from tests.factories import build_file, build_file_revision, build_workspace_membership
from tests.services.kb.conftest import KBActors

pytestmark = pytest.mark.asyncio

_UNREADABLE = "This file couldn't be read. Check that it opens, then upload it again."


async def _upload_without_text(
    db: AsyncSession, actors: KBActors, *, extraction_status: str, error: str | None = None
) -> tuple[KBDocument, FileRevision, Job]:
    file = build_file(workspace=actors.workspace)
    revision = build_file_revision(file)
    db.add_all([file, revision])
    await db.flush()
    job = await enqueue_job(
        db,
        kind="files.extract",
        workspace_id=actors.workspace.id,
        subject_type="file_revision",
        subject_id=revision.id,
        payload={"file_id": str(file.id), "revision_id": str(revision.id)},
        content_hash=revision.content_hash,
    )
    job.status = extraction_status
    job.last_error_code = ExtractionFailedError.__name__ if error else None
    job.last_error_message = error
    document = await create_kb_document(
        db,
        workspace_id=actors.workspace.id,
        source_type="upload",
        title="Upload",
        file_revision_id=revision.id,
        annotate=False,
    )
    # Ingestion runs after the upload has committed.
    await db.commit()
    return document, revision, job


async def _ingest(db: AsyncSession, actors: KBActors, document: KBDocument) -> None:
    await ingest_kb_document(
        db,
        document_id=document.id,
        workspace_id=actors.workspace.id,
        initiated_by_user_id=actors.user.id,
    )


async def test_ingest_waits_for_queued_extraction_without_spending_an_attempt(
    db_session: AsyncSession, kb_actors: KBActors
) -> None:
    document, _, _ = await _upload_without_text(
        db_session, kb_actors, extraction_status=JOB_STATUS_PENDING
    )

    with pytest.raises(JobDeferredError):
        await _ingest(db_session, kb_actors, document)

    await db_session.refresh(document)
    assert document.status == "pending"
    assert document.processing_attempts == 0


async def test_ingest_fails_at_once_with_the_extraction_error(
    db_session: AsyncSession, kb_actors: KBActors
) -> None:
    document, _, _ = await _upload_without_text(
        db_session, kb_actors, extraction_status=JOB_STATUS_FAILED, error=_UNREADABLE
    )

    with pytest.raises(JobFailedError):
        await _ingest(db_session, kb_actors, document)

    await db_session.refresh(document)
    assert document.status == "error"
    assert document.processing_error == _UNREADABLE


async def test_reprocess_retries_failed_extraction_and_ingests_once_text_exists(
    db_session: AsyncSession, kb_actors: KBActors
) -> None:
    document, revision, failed = await _upload_without_text(
        db_session, kb_actors, extraction_status=JOB_STATUS_FAILED, error="Out of memory"
    )
    document.status = "error"
    membership = build_workspace_membership(
        workspace_id=kb_actors.workspace.id, user_id=kb_actors.user.id, role=WorkspaceRole.MEMBER
    )
    db_session.add(membership)
    await db_session.flush()

    await reprocess_document(
        db_session,
        request=Request({"type": "http", "method": "POST", "path": "/", "headers": []}),
        actor=kb_actors.user,
        workspace=kb_actors.workspace,
        membership=membership,
        document_id=document.id,
    )

    retry = await db_session.scalar(
        select(Job).where(
            Job.kind == "files.extract", Job.subject_id == revision.id, Job.id != failed.id
        )
    )
    assert retry is not None
    assert retry.status == JOB_STATUS_PENDING
    with pytest.raises(JobDeferredError):
        await _ingest(db_session, kb_actors, document)

    # The retried extraction succeeds.
    revision.markdown_object_key = f"workspaces/{kb_actors.workspace.id}/retried.md"
    await get_storage_provider().put_object(
        private_ref_from_key(revision.markdown_object_key),
        b"# Retried\n\nRecovered orbital knowledge.",
        content_type="text/markdown",
    )
    retry.status = JOB_STATUS_SUCCEEDED
    await db_session.flush()
    await _ingest(db_session, kb_actors, document)

    await db_session.refresh(document)
    assert document.status == "ready"
    assert "Recovered orbital knowledge" in (document.content_md or "")
