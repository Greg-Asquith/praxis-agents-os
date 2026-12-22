# apps/api/tests/services/files/test_extraction_final_failure.py

"""Tests for extraction failure through the job harness."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.settings import settings
from models.files import File, FileRevision
from models.jobs import Job
from services.files.extract_revision_markdown import FAILURE_MESSAGES
from services.files.fail_file_processing import SLOW_FAILURE_MESSAGE
from services.files.utils import private_ref_from_key, revision_object_key
from services.jobs.domain import JOB_STATUS_FAILED, JOB_STATUS_PENDING, JOB_STATUS_RUNNING
from services.jobs.enqueue_job import enqueue_job
from services.jobs.execute_claimed_job import execute_claimed_job
from services.storage.factory import get_storage_provider
from tests.factories import build_file, build_file_revision, build_user, build_workspace
from tests.support.storage import reset_storage_provider_cache
from utils.document_markdown import DocumentConversionError

pytestmark = pytest.mark.asyncio

_OWNER = "extract-failure-test"


@pytest.fixture
def local_storage_settings(tmp_path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(settings, "STORAGE_PROVIDER", "local_fs")
    monkeypatch.setattr(settings, "LOCAL_STORAGE_ROOT", str(tmp_path))
    monkeypatch.setattr(settings, "APP_BASE_URL", "http://testserver")
    reset_storage_provider_cache()
    try:
        yield
    finally:
        reset_storage_provider_cache()


async def test_extraction_fails_the_file_only_after_attempts_exhaust(
    committed_db_session_factory: async_sessionmaker[AsyncSession],
    local_storage_settings: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import services.files.extract_revision_markdown as routing_module

    async def slow_convert(*_args, **_kwargs):
        raise DocumentConversionError("Passed the time limit.", code="timeout")

    monkeypatch.setattr(routing_module, "convert_document_to_markdown", slow_convert)
    await _clear_jobs(committed_db_session_factory)
    async with committed_db_session_factory() as db:
        file, revision, user = await _persist_extractable_file(db)
        job = await enqueue_job(
            db,
            kind="files.extract",
            workspace_id=file.workspace_id,
            subject_type="file_revision",
            subject_id=revision.id,
            payload={"file_id": str(file.id), "revision_id": str(revision.id)},
            content_hash=revision.content_hash,
            max_attempts=2,
            initiated_by_user_id=user.id,
        )
        job_id = job.id
        await db.commit()

    await _attempt(committed_db_session_factory, job_id)
    async with committed_db_session_factory() as db:
        job = await db.get(Job, job_id)
        assert job is not None
        assert job.status == JOB_STATUS_PENDING
        unfinished = await db.get(File, file.id)
        assert unfinished is not None
        assert unfinished.processing_status == "processing"

    await _attempt(committed_db_session_factory, job_id)
    async with committed_db_session_factory() as db:
        job = await db.get(Job, job_id)
        assert job is not None
        assert job.status == JOB_STATUS_FAILED
        file = await db.get(File, file.id)
        assert file is not None
        assert file.processing_status == "error"
        assert file.processing_error == SLOW_FAILURE_MESSAGE

    await _clear_jobs(committed_db_session_factory)


async def test_unreadable_file_fails_the_job_and_file_at_once(
    committed_db_session_factory: async_sessionmaker[AsyncSession],
    local_storage_settings: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import services.files.extract_revision_markdown as routing_module

    async def fail_convert(*_args, **_kwargs):
        raise DocumentConversionError("Document could not be converted to markdown: bad xref")

    monkeypatch.setattr(routing_module, "convert_document_to_markdown", fail_convert)
    await _clear_jobs(committed_db_session_factory)
    async with committed_db_session_factory() as db:
        file, revision, user = await _persist_extractable_file(db)
        job = await enqueue_job(
            db,
            kind="files.extract",
            workspace_id=file.workspace_id,
            subject_type="file_revision",
            subject_id=revision.id,
            payload={"file_id": str(file.id), "revision_id": str(revision.id)},
            content_hash=revision.content_hash,
            max_attempts=3,
            initiated_by_user_id=user.id,
        )
        job_id = job.id
        await db.commit()

    await _attempt(committed_db_session_factory, job_id)
    async with committed_db_session_factory() as db:
        job = await db.get(Job, job_id)
        assert job is not None
        assert job.status == JOB_STATUS_FAILED
        assert job.attempts == 1
        failed = await db.get(File, file.id)
        assert failed is not None
        assert failed.processing_status == "error"
        assert failed.processing_error == FAILURE_MESSAGES["unreadable"]

    await _clear_jobs(committed_db_session_factory)


async def test_busy_converter_defers_extraction_without_spending_an_attempt(
    committed_db_session_factory: async_sessionmaker[AsyncSession],
    local_storage_settings: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import services.files.extract_revision_markdown as routing_module

    async def busy_pool(*_args, **_kwargs):
        raise DocumentConversionError("Document processing is busy.", code="busy")

    monkeypatch.setattr(routing_module, "convert_document_to_markdown", busy_pool)
    await _clear_jobs(committed_db_session_factory)
    async with committed_db_session_factory() as db:
        file, revision, user = await _persist_extractable_file(db)
        job = await enqueue_job(
            db,
            kind="files.extract",
            workspace_id=file.workspace_id,
            subject_type="file_revision",
            subject_id=revision.id,
            payload={"file_id": str(file.id), "revision_id": str(revision.id)},
            content_hash=revision.content_hash,
            max_attempts=1,
            initiated_by_user_id=user.id,
        )
        job_id = job.id
        await db.commit()

    await _attempt(committed_db_session_factory, job_id)
    async with committed_db_session_factory() as db:
        job = await db.get(Job, job_id)
        assert job is not None
        assert job.status == JOB_STATUS_PENDING
        assert job.attempts == 0
        waiting = await db.get(File, file.id)
        assert waiting is not None
        assert waiting.processing_status == "processing"

    await _clear_jobs(committed_db_session_factory)


async def _attempt(session_factory: async_sessionmaker[AsyncSession], job_id: UUID) -> None:
    """Claims this job the way the worker does and runs it, whatever else is due."""
    now = datetime.now(UTC)
    async with session_factory() as db:
        job = await db.get(Job, job_id)
        assert job is not None
        job.status = JOB_STATUS_RUNNING
        job.attempts += 1
        job.locked_by = _OWNER
        job.locked_at = now
        job.lock_expires_at = now + timedelta(minutes=1)
        await db.commit()
        lease_token = job.lease_token
    await execute_claimed_job(job_id, lease_token=lease_token)


async def _persist_extractable_file(db: AsyncSession) -> tuple[File, FileRevision, object]:
    workspace = build_workspace(slug=f"extract-notify-{uuid4().hex[:8]}")
    user = build_user(email=f"extract-notify-{uuid4().hex}@example.com")
    file = build_file(
        workspace=workspace,
        name="report.pdf",
        content_type="application/pdf",
        extension=".pdf",
        processing_status="pending",
    )
    db.add_all([workspace, user])
    await db.flush()
    db.add(file)
    await db.flush()
    revision_id = uuid4()
    object_key = revision_object_key(workspace.id, file.id, revision_id, ".pdf")
    await get_storage_provider().put_object(
        private_ref_from_key(object_key),
        b"%PDF-1.1",
        content_type="application/pdf",
    )
    revision = build_file_revision(
        file,
        revision_id=revision_id,
        object_key=object_key,
        content_type="application/pdf",
        extension=".pdf",
        created_by_user_id=user.id,
    )
    db.add(revision)
    await db.flush()
    file.current_revision_id = revision.id
    file.revision_count = 1
    await db.flush()
    return file, revision, user


async def _clear_jobs(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as db:
        await db.execute(delete(Job))
        await db.commit()
