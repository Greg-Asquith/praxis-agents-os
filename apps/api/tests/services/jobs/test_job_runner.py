# apps/api/tests/services/jobs/test_job_runner.py

"""Worker-level tests for the generic job runner."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import services.jobs.execute_claimed_job as execute_module
import services.jobs.heartbeat_job_lease as heartbeat_module
import workers.job_runner as job_runner
from core.database import (
    get_maintenance_async_db_session_factory,
    set_session_tenant_context,
)
from core.settings import settings
from models.agent import Agent
from models.jobs import Job
from models.user import User
from models.workspace import Workspace
from services.jobs.domain import (
    JOB_STATUS_FAILED,
    JOB_STATUS_PENDING,
    JOB_STATUS_RUNNING,
    JOB_STATUS_SUCCEEDED,
    JobDeferredError,
)
from services.jobs.enqueue_job import enqueue_job
from services.jobs.execute_claimed_job import execute_claimed_job
from services.jobs.heartbeat_job_lease import heartbeat_job_lease
from services.jobs.reclaim_stale_jobs import reclaim_stale_jobs
from services.jobs.registry import JOB_HANDLERS, job_handler
from services.jobs.renew_job_lease import renew_job_lease
from tests.factories import build_user, build_workspace
from workers.prompt_jobs import PromptJobLane

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def registered_job_kind() -> AsyncIterator[str]:
    kind = f"tests.job_runner.{uuid4().hex}"

    async def handler(_db: AsyncSession, job: Job) -> None:
        job.payload = {**job.payload, "handled": True}

    job_handler(kind=kind, timeout=30.0)(handler)
    try:
        yield kind
    finally:
        JOB_HANDLERS.pop(kind, None)


async def _clear_jobs(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as db:
        await db.execute(delete(Job))
        await db.commit()


async def test_run_once_executes_registered_kind(
    committed_db_session_factory: async_sessionmaker[AsyncSession],
    registered_job_kind: str,
) -> None:
    await _clear_jobs(committed_db_session_factory)
    async with committed_db_session_factory() as db:
        job = await enqueue_job(db, kind=registered_job_kind)
        job_id = job.id
        await db.commit()

    attempted = await job_runner.run_once(owner_instance_id="test-worker")

    assert attempted >= 1
    async with committed_db_session_factory() as db:
        job = await db.get(Job, job_id)
        assert job is not None
        assert job.status == JOB_STATUS_SUCCEEDED
        assert job.payload["handled"] is True
    await _clear_jobs(committed_db_session_factory)


async def test_run_once_executes_claimed_jobs_concurrently(
    committed_db_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kind = f"tests.job_runner.parallel.{uuid4().hex}"
    both_started = asyncio.Event()
    active = 0
    peak_active = 0
    warning_passes = 0

    async def handler(_db: AsyncSession, _job: Job) -> None:
        nonlocal active, peak_active
        active += 1
        peak_active = max(peak_active, active)
        if active == 2:
            both_started.set()
        try:
            await asyncio.wait_for(both_started.wait(), timeout=30)
        finally:
            active -= 1

    async def record_warning_pass(_db: AsyncSession) -> None:
        nonlocal warning_passes
        warning_passes += 1

    job_handler(kind=kind, timeout=30.0)(handler)
    monkeypatch.setattr(settings, "WORKER_MAX_CONCURRENT_RUNS", 2)
    monkeypatch.setattr(job_runner, "log_job_concurrency_warnings", record_warning_pass)
    try:
        await _clear_jobs(committed_db_session_factory)
        async with committed_db_session_factory() as db:
            for index in range(3):
                await enqueue_job(db, kind=kind, payload={"index": index})
            await db.commit()

        attempted = await asyncio.wait_for(
            job_runner.run_once(owner_instance_id="parallel-worker", batch_size=3),
            timeout=30,
        )

        assert attempted == 3
        assert peak_active == 2
        assert warning_passes == 1
    finally:
        JOB_HANDLERS.pop(kind, None)
        await _clear_jobs(committed_db_session_factory)


async def test_heartbeat_extends_lease_past_original_expiry(
    committed_db_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _clear_jobs(committed_db_session_factory)
    original_expiry = datetime.now(UTC) + timedelta(seconds=5)
    async with committed_db_session_factory() as db:
        job = Job(
            kind="tests.job_runner.heartbeat",
            status=JOB_STATUS_RUNNING,
            attempts=1,
            locked_by="heartbeat-worker",
            locked_at=datetime.now(UTC),
            lock_expires_at=original_expiry,
        )
        db.add(job)
        await db.commit()
        job_id = job.id
        lease_token = job.lease_token

    renewed = asyncio.Event()

    async def observed_renewal(*args, **kwargs) -> bool:
        result = await renew_job_lease(*args, **kwargs)
        if result:
            renewed.set()
        return result

    monkeypatch.setattr(heartbeat_module, "renew_job_lease", observed_renewal)
    stop = asyncio.Event()
    heartbeat_task = asyncio.create_task(
        heartbeat_job_lease(
            job_id=job_id,
            lease_token=lease_token,
            lease_expires_at=original_expiry,
            stop=stop,
            interval_seconds=0.01,
            lock_ttl_seconds=60,
        )
    )
    try:
        await asyncio.wait_for(renewed.wait(), timeout=30)
    finally:
        stop.set()
        await heartbeat_task

    async with committed_db_session_factory() as db:
        assert await reclaim_stale_jobs(db, now=original_expiry + timedelta(seconds=1)) == 0
        await db.commit()
    await _clear_jobs(committed_db_session_factory)


async def test_runner_cancels_handler_after_a_newer_attempt_takes_the_lease(
    committed_db_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kind = f"tests.job_runner.lease_loss.{uuid4().hex}"
    owner_instance_id = "same-worker"
    handler_started = asyncio.Event()
    handler_cancelled = asyncio.Event()
    handler_completed = False

    async def handler(_db: AsyncSession, _job: Job) -> None:
        nonlocal handler_completed
        handler_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            handler_cancelled.set()
            raise
        handler_completed = True

    async def fast_heartbeat(**kwargs) -> None:
        await heartbeat_job_lease(
            **kwargs,
            interval_seconds=0.01,
            lock_ttl_seconds=30,
        )

    job_handler(kind=kind, timeout=30.0)(handler)
    monkeypatch.setattr(execute_module, "heartbeat_job_lease", fast_heartbeat)
    await _clear_jobs(committed_db_session_factory)
    try:
        async with committed_db_session_factory() as db:
            job = Job(
                kind=kind,
                status=JOB_STATUS_RUNNING,
                attempts=1,
                locked_by=owner_instance_id,
                locked_at=datetime.now(UTC),
                lock_expires_at=datetime.now(UTC) + timedelta(minutes=1),
            )
            db.add(job)
            await db.commit()
            job_id = job.id
            stale_token = job.lease_token

        execution_task = asyncio.create_task(execute_claimed_job(job_id, lease_token=stale_token))
        await asyncio.wait_for(handler_started.wait(), timeout=30)

        async with committed_db_session_factory() as db:
            persisted = await db.get(Job, job_id)
            assert persisted is not None
            persisted.lease_token = uuid4()
            persisted.locked_at = datetime.now(UTC)
            persisted.lock_expires_at = datetime.now(UTC) + timedelta(minutes=1)
            await db.commit()

        await asyncio.wait_for(handler_cancelled.wait(), timeout=30)
        await asyncio.wait_for(execution_task, timeout=30)

        async with committed_db_session_factory() as db:
            persisted = await db.get(Job, job_id)
            assert persisted is not None
            assert persisted.status == JOB_STATUS_RUNNING
            assert persisted.lease_token != stale_token
        assert handler_completed is False
    finally:
        JOB_HANDLERS.pop(kind, None)
        await _clear_jobs(committed_db_session_factory)


async def test_runner_cancels_handler_when_renewal_keeps_failing_past_expiry(
    committed_db_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kind = f"tests.job_runner.renewal_outage.{uuid4().hex}"
    renewal_attempts = 0
    handler_cancelled = asyncio.Event()

    async def handler(_db: AsyncSession, _job: Job) -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            handler_cancelled.set()
            raise

    async def failing_renewal(*_args, **_kwargs) -> bool:
        nonlocal renewal_attempts
        renewal_attempts += 1
        raise OSError("database unreachable")

    async def fast_heartbeat(**kwargs) -> None:
        await heartbeat_job_lease(**kwargs, interval_seconds=0.01)

    job_handler(kind=kind, timeout=30.0)(handler)
    monkeypatch.setattr(heartbeat_module, "renew_job_lease", failing_renewal)
    monkeypatch.setattr(execute_module, "heartbeat_job_lease", fast_heartbeat)
    await _clear_jobs(committed_db_session_factory)
    try:
        async with committed_db_session_factory() as db:
            job = Job(
                kind=kind,
                status=JOB_STATUS_RUNNING,
                attempts=1,
                locked_by="outage-worker",
                locked_at=datetime.now(UTC),
                lock_expires_at=datetime.now(UTC) + timedelta(seconds=1),
            )
            db.add(job)
            await db.commit()
            job_id = job.id
            lease_token = job.lease_token

        await asyncio.wait_for(execute_claimed_job(job_id, lease_token=lease_token), timeout=30)

        assert handler_cancelled.is_set()
        assert renewal_attempts > 0
        async with committed_db_session_factory() as db:
            persisted = await db.get(Job, job_id)
            assert persisted is not None
            assert persisted.status == JOB_STATUS_RUNNING
            assert persisted.last_error_code is None
    finally:
        JOB_HANDLERS.pop(kind, None)
        await _clear_jobs(committed_db_session_factory)


async def _run_worker_pass() -> None:
    assert await job_runner.run_once(owner_instance_id="test-worker") >= 1


async def _run_api_lane() -> None:
    lane = PromptJobLane()
    await lane._fill()
    assert lane._running
    await asyncio.gather(*lane._running)


@pytest.mark.parametrize("run_jobs", [_run_worker_pass, _run_api_lane])
async def test_workspace_handler_cannot_read_another_workspaces_rows(
    committed_db_session_factory: async_sessionmaker[AsyncSession],
    run_jobs: Callable[[], Awaitable[None]],
) -> None:
    kind = f"tests.job_runner.rls.{uuid4().hex}"

    async def handler(db: AsyncSession, job: Job) -> None:
        job.payload = {
            **job.payload,
            "visible_agents": await db.scalar(select(func.count()).select_from(Agent)),
        }

    job_handler(kind=kind, timeout=30.0, prompt=True)(handler)
    user = build_user(email=f"job-rls-{uuid4().hex}@example.com")
    workspace_a = build_workspace(slug=f"job-rls-a-{uuid4().hex[:8]}")
    workspace_b = build_workspace(slug=f"job-rls-b-{uuid4().hex[:8]}")
    try:
        await _clear_jobs(committed_db_session_factory)
        async with committed_db_session_factory() as db:
            db.add_all([user, workspace_a, workspace_b])
            await db.commit()
            await set_session_tenant_context(
                db,
                workspace_id=workspace_a.id,
                user_id=user.id,
            )
            db.add(
                Agent(
                    name="Visible",
                    slug=f"visible-{uuid4().hex[:8]}",
                    instructions="Visible to workspace A.",
                    workspace_id=workspace_a.id,
                    created_by=user.id,
                )
            )
            await db.commit()
            await set_session_tenant_context(
                db,
                workspace_id=workspace_b.id,
                user_id=user.id,
            )
            db.add(
                Agent(
                    name="Hidden",
                    slug=f"hidden-{uuid4().hex[:8]}",
                    instructions="Hidden in workspace B.",
                    workspace_id=workspace_b.id,
                    created_by=user.id,
                )
            )
            await db.commit()
            job = await enqueue_job(db, kind=kind, workspace_id=workspace_a.id)
            job_id = job.id
            await db.commit()

        await run_jobs()

        async with get_maintenance_async_db_session_factory()() as maintenance_db:
            persisted = await maintenance_db.get(Job, job_id)
            assert persisted is not None
            assert persisted.last_error_code is None
            assert persisted.payload["visible_agents"] == 1
    finally:
        JOB_HANDLERS.pop(kind, None)
        async with get_maintenance_async_db_session_factory()() as maintenance_db:
            await maintenance_db.execute(delete(Job).where(Job.kind == kind))
            await maintenance_db.execute(
                delete(Agent).where(Agent.workspace_id.in_([workspace_a.id, workspace_b.id]))
            )
            await maintenance_db.execute(
                delete(Workspace).where(Workspace.id.in_([workspace_a.id, workspace_b.id]))
            )
            await maintenance_db.execute(delete(User).where(User.id == user.id))
            await maintenance_db.commit()


async def test_handler_exception_retries(
    committed_db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    kind = f"tests.job_runner.error.{uuid4().hex}"

    async def handler(_db: AsyncSession, _job: Job) -> None:
        raise ValueError("bad handler")

    job_handler(kind=kind, timeout=30.0)(handler)
    try:
        await _clear_jobs(committed_db_session_factory)
        async with committed_db_session_factory() as db:
            job = await enqueue_job(db, kind=kind, max_attempts=2)
            job_id = job.id
            await db.commit()

        attempted = await job_runner.run_once(owner_instance_id="test-worker")

        assert attempted >= 1
        async with committed_db_session_factory() as db:
            job = await db.get(Job, job_id)
            assert job is not None
            assert job.status == JOB_STATUS_PENDING
            assert job.last_error_code == "ValueError"
    finally:
        JOB_HANDLERS.pop(kind, None)
        await _clear_jobs(committed_db_session_factory)


async def test_deferred_handler_waits_without_spending_an_attempt(
    committed_db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    kind = f"tests.job_runner.deferred.{uuid4().hex}"

    async def handler(_db: AsyncSession, _job: Job) -> None:
        raise JobDeferredError("waiting for input", delay_seconds=600)

    job_handler(kind=kind, timeout=30.0)(handler)
    try:
        await _clear_jobs(committed_db_session_factory)
        async with committed_db_session_factory() as db:
            job = await enqueue_job(db, kind=kind, max_attempts=1)
            job_id = job.id
            await db.commit()

        await job_runner.run_once(owner_instance_id="test-worker")

        async with committed_db_session_factory() as db:
            job = await db.get(Job, job_id)
            assert job is not None
            assert job.status == JOB_STATUS_PENDING
            assert job.attempts == 0
            assert job.run_after > datetime.now(UTC) + timedelta(minutes=5)
    finally:
        JOB_HANDLERS.pop(kind, None)
        await _clear_jobs(committed_db_session_factory)


async def test_handler_timeout_records_retryable_failure(
    committed_db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    kind = f"tests.job_runner.timeout.{uuid4().hex}"

    async def handler(_db: AsyncSession, _job: Job) -> None:
        await asyncio.sleep(1)

    job_handler(kind=kind, timeout=0.01)(handler)
    try:
        await _clear_jobs(committed_db_session_factory)
        async with committed_db_session_factory() as db:
            job = await enqueue_job(db, kind=kind, max_attempts=2)
            job_id = job.id
            await db.commit()

        attempted = await job_runner.run_once(owner_instance_id="test-worker")

        assert attempted >= 1
        async with committed_db_session_factory() as db:
            job = await db.get(Job, job_id)
            assert job is not None
            assert job.status == JOB_STATUS_PENDING
            assert job.last_error_code == "handler_timeout"
    finally:
        JOB_HANDLERS.pop(kind, None)
        await _clear_jobs(committed_db_session_factory)


async def test_unknown_persisted_kind_fails_terminal(
    committed_db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await _clear_jobs(committed_db_session_factory)
    async with committed_db_session_factory() as db:
        job = Job(kind="tests.removed", max_attempts=5)
        db.add(job)
        await db.commit()
        job_id = job.id

    attempted = await job_runner.run_once(owner_instance_id="test-worker")

    assert attempted >= 1
    async with committed_db_session_factory() as db:
        job = await db.scalar(select(Job).where(Job.id == job_id))
        assert job is not None
        assert job.status == JOB_STATUS_FAILED
        assert job.last_error_code == "unknown_kind"
        assert job.attempts == 1
    await _clear_jobs(committed_db_session_factory)


async def test_execute_claimed_job_skips_expired_lease(
    committed_db_session_factory: async_sessionmaker[AsyncSession],
    registered_job_kind: str,
) -> None:
    await _clear_jobs(committed_db_session_factory)
    async with committed_db_session_factory() as db:
        job = Job(
            kind=registered_job_kind,
            status=JOB_STATUS_RUNNING,
            attempts=1,
            locked_by="test-worker",
            locked_at=datetime.now(UTC) - timedelta(minutes=10),
            lock_expires_at=datetime.now(UTC) - timedelta(minutes=5),
            payload={},
        )
        db.add(job)
        await db.commit()
        job_id = job.id
        lease_token = job.lease_token

    await execute_claimed_job(job_id, lease_token=lease_token)

    async with committed_db_session_factory() as db:
        job = await db.scalar(select(Job).where(Job.id == job_id))
        assert job is not None
        assert job.status == JOB_STATUS_RUNNING
        assert "handled" not in job.payload
    await _clear_jobs(committed_db_session_factory)
