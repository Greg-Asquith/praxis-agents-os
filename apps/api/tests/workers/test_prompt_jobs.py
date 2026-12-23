# apps/api/tests/workers/test_prompt_jobs.py

"""The API's job lane: wake-up, fallback, and shutdown."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.notifications import NotificationListener
from core.settings import settings
from models.jobs import Job
from services.jobs.claim_next_job import ClaimedJob
from services.jobs.domain import JOB_READY_CHANNEL, JOB_STATUS_PENDING, JOB_STATUS_SUCCEEDED
from services.jobs.enqueue_job import enqueue_job
from services.jobs.registry import JOB_HANDLERS, job_handler
from tests.support.database import make_async_test_database_url
from workers import prompt_jobs as module
from workers.prompt_jobs import PromptJobLane

pytestmark = pytest.mark.asyncio

SessionFactory = async_sessionmaker[AsyncSession]


@dataclass
class LaneProbe:
    """Records what the lane ran and when it found the queue empty."""

    kind: str
    handled: list[str] = field(default_factory=list)
    started: asyncio.Event = field(default_factory=asyncio.Event)
    idle: asyncio.Event = field(default_factory=asyncio.Event)
    release: asyncio.Event = field(default_factory=asyncio.Event)


@pytest_asyncio.fixture
async def probe(
    committed_db_session_factory: SessionFactory, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[LaneProbe]:
    # A prompt job another test left behind would take a slot.
    async with committed_db_session_factory() as db:
        await db.execute(delete(Job))
        await db.commit()
    probe = LaneProbe(kind=f"tests.prompt.{uuid4().hex}")
    probe.release.set()
    claim_next_job = module.claim_next_job

    async def handler(_db: AsyncSession, job: Job) -> None:
        probe.started.set()
        await probe.release.wait()
        probe.handled.append(job.payload["name"])

    async def claim_and_report(**kwargs) -> ClaimedJob | None:
        claim = await claim_next_job(**kwargs)
        if claim is None:
            probe.idle.set()
        return claim

    monkeypatch.setattr(module, "claim_next_job", claim_and_report)
    job_handler(kind=probe.kind, timeout=30.0, prompt=True)(handler)
    try:
        yield probe
    finally:
        JOB_HANDLERS.pop(probe.kind, None)


async def _enqueue(session_factory: SessionFactory, kind: str, name: str) -> UUID:
    async with session_factory() as db:
        job = await enqueue_job(db, kind=kind, payload={"name": name})
        await db.commit()
        return job.id


async def _wait_for_running_job(probe: LaneProbe, lane: PromptJobLane) -> None:
    await asyncio.wait_for(probe.started.wait(), timeout=30)
    await asyncio.wait(set(lane._running), timeout=30)


async def test_commit_wakes_the_lane_and_a_rolled_back_job_never_runs(
    committed_db_session_factory: SessionFactory,
    migrated_test_database: str,
    monkeypatch: pytest.MonkeyPatch,
    probe: LaneProbe,
) -> None:
    # Only the notification can start the job inside this test's timeout.
    monkeypatch.setattr(module, "_POLL_SECONDS", 3600)
    lane = PromptJobLane()
    listener = NotificationListener(
        {JOB_READY_CHANNEL: lane.on_job_ready},
        database_url=make_async_test_database_url(migrated_test_database),
    )
    listener.start()
    try:
        await asyncio.wait_for(listener.listening.wait(), timeout=30)
        lane.start()
        await asyncio.wait_for(probe.idle.wait(), timeout=30)

        async with committed_db_session_factory() as db:
            await enqueue_job(db, kind=probe.kind, payload={"name": "rolled back"})
            await db.rollback()
        job_id = await _enqueue(committed_db_session_factory, probe.kind, "committed")
        await _wait_for_running_job(probe, lane)
    finally:
        await lane.stop()
        await listener.stop()

    assert probe.handled == ["committed"]
    async with committed_db_session_factory() as db:
        assert (await db.get(Job, job_id)).status == JOB_STATUS_SUCCEEDED


async def test_timed_look_finds_unannounced_work_and_leaves_other_kinds_queued(
    committed_db_session_factory: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
    probe: LaneProbe,
) -> None:
    monkeypatch.setattr(module, "_POLL_SECONDS", 0.01)
    lane = PromptJobLane()
    lane.start()
    try:
        await asyncio.wait_for(probe.idle.wait(), timeout=30)
        sweep_id = await _enqueue(committed_db_session_factory, "jobs.sweep_terminal", "sweep")
        await _enqueue(committed_db_session_factory, probe.kind, "unannounced")
        await _wait_for_running_job(probe, lane)
    finally:
        await lane.stop()

    assert probe.handled == ["unannounced"]
    async with committed_db_session_factory() as db:
        sweep = await db.get(Job, sweep_id)
        assert (sweep.status, sweep.attempts) == (JOB_STATUS_PENDING, 0)


async def test_stop_returns_a_running_job_to_the_queue_with_its_attempt(
    committed_db_session_factory: SessionFactory,
    probe: LaneProbe,
) -> None:
    probe.release.clear()
    job_id = await _enqueue(committed_db_session_factory, probe.kind, "interrupted")
    lane = PromptJobLane()
    lane.start()
    await asyncio.wait_for(probe.started.wait(), timeout=30)

    await asyncio.wait_for(lane.stop(), timeout=30)

    assert probe.handled == []
    async with committed_db_session_factory() as db:
        job = await db.get(Job, job_id)
        assert (job.status, job.attempts) == (JOB_STATUS_PENDING, 0)
        assert (job.locked_by, job.lock_expires_at) == (None, None)

    # The next instance takes it at once.
    probe.release.set()
    successor = PromptJobLane()
    probe.started.clear()
    successor.start()
    try:
        await _wait_for_running_job(probe, successor)
    finally:
        await successor.stop()
    assert probe.handled == ["interrupted"]


async def test_a_long_running_kind_leaves_a_slot_for_other_work(
    committed_db_session_factory: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
    probe: LaneProbe,
) -> None:
    monkeypatch.setattr(settings, "JOBS_API_CONCURRENCY", 2)
    long_kinds = [f"{probe.kind}.merge", f"{probe.kind}.import"]
    long_started: list[str] = []

    async def long_handler(_db: AsyncSession, job: Job) -> None:
        long_started.append(job.payload["name"])
        await asyncio.Event().wait()

    for long_kind in long_kinds:
        job_handler(kind=long_kind, timeout=30.0, prompt=True, long_running=True)(long_handler)
    await _enqueue(committed_db_session_factory, long_kinds[0], "merge")
    await _enqueue(committed_db_session_factory, long_kinds[1], "import")
    await _enqueue(committed_db_session_factory, probe.kind, "upload")
    lane = PromptJobLane()
    lane.start()
    try:
        await asyncio.wait_for(probe.started.wait(), timeout=30)
        # The upload's slot is free again, and the other long job still can't take it.
        await asyncio.wait_for(probe.idle.wait(), timeout=30)
    finally:
        await lane.stop()
        for long_kind in long_kinds:
            JOB_HANDLERS.pop(long_kind)

    assert probe.handled == ["upload"]
    assert long_started == ["merge"]
