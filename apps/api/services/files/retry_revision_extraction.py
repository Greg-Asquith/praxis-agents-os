# apps/api/services/files/retry_revision_extraction.py

"""Queues text extraction again for a revision whose extraction ended without text."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from models.files import FileRevision
from services.files.contract import is_editable, is_ingestible
from services.files.domain import EXTRACT_FILE_MARKDOWN_KIND
from services.files.utils import latest_extraction_job, lock_current_revision_file
from services.jobs.domain import IN_FLIGHT_JOB_STATUSES
from services.jobs.enqueue_job import enqueue_job


async def retry_revision_extraction(
    db: AsyncSession, *, revision: FileRevision, initiated_by_user_id: UUID | None
) -> bool:
    """Returns whether extraction was queued: only when the revision has no text and none runs."""
    if (
        revision.scope != "workspace"
        or revision.markdown_object_key is not None
        or is_editable(revision.content_type)
        or not is_ingestible(revision.content_type)
    ):
        return False
    job = await latest_extraction_job(db, revision)
    if job is not None and job.status in IN_FLIGHT_JOB_STATUSES:
        return False
    file = await lock_current_revision_file(
        db,
        file_id=revision.file_id,
        revision_id=revision.id,
        workspace_id=revision.workspace_id,
    )
    if file is not None:
        file.processing_status = "pending"
        file.processing_error = None
        file.processing_attempts = 0
    await enqueue_job(
        db,
        kind=EXTRACT_FILE_MARKDOWN_KIND,
        workspace_id=revision.workspace_id,
        subject_type="file_revision",
        subject_id=revision.id,
        payload={"file_id": str(revision.file_id), "revision_id": str(revision.id)},
        content_hash=revision.content_hash,
        initiated_by_user_id=initiated_by_user_id,
    )
    return True
