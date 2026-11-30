# apps/api/services/jobs/handlers/sweep_open_media_generations.py

"""Finds paid video calls their runs left open and settles each in its own workspace."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.jobs import Job
from services.agents.runtime.tools.video.settle_open_generations import (
    find_open_generations,
    settle_open_generation,
)
from services.jobs.domain import IN_FLIGHT_JOB_STATUSES
from services.jobs.enqueue_job import enqueue_job
from services.jobs.registry import job_handler

SWEEP_OPEN_MEDIA_GENERATIONS_KIND = "media_generations.sweep_open"
SETTLE_MEDIA_GENERATION_KIND = "media_generations.settle"
SWEEP_INTERVAL = timedelta(minutes=5)
# Room for one read of a finished clip from Google and its save.
SETTLE_TIMEOUT_SECONDS = 300.0


@job_handler(kind=SWEEP_OPEN_MEDIA_GENERATIONS_KIND, timeout=120.0)
async def sweep_open_media_generations(db: AsyncSession, job: Job) -> None:
    """Enqueues one settle job per open call, then the next sweep, in one transaction."""
    for record_id, workspace_id, user_id in await find_open_generations(db):
        await enqueue_job(
            db,
            kind=SETTLE_MEDIA_GENERATION_KIND,
            workspace_id=workspace_id,
            concurrency_user_id=user_id,
            subject_type="media_generation",
            subject_id=record_id,
            content_hash=f"settle-media-generation:{record_id}",
        )
    await enqueue_job(
        db,
        kind=SWEEP_OPEN_MEDIA_GENERATIONS_KIND,
        payload={"scheduled_by_job_id": str(job.id)},
        content_hash=f"sweep-open-media-generations:{job.id}",
        run_after=datetime.now(UTC) + SWEEP_INTERVAL,
    )


@job_handler(kind=SETTLE_MEDIA_GENERATION_KIND, timeout=SETTLE_TIMEOUT_SECONDS, max_attempts=3)
async def settle_media_generation_job(db: AsyncSession, job: Job) -> None:
    """Settles one open call under the workspace's tenant context."""
    if job.workspace_id is None or job.subject_id is None:
        return
    await settle_open_generation(db, job.subject_id)


async def ensure_open_media_generations_sweep_job(db: AsyncSession) -> Job:
    """Ensures an open media generation sweep is pending or running."""
    existing = await db.scalar(
        select(Job).where(
            Job.kind == SWEEP_OPEN_MEDIA_GENERATIONS_KIND,
            Job.status.in_(IN_FLIGHT_JOB_STATUSES),
        )
    )
    if existing is not None:
        return existing
    return await enqueue_job(
        db,
        kind=SWEEP_OPEN_MEDIA_GENERATIONS_KIND,
        content_hash="sweep-open-media-generations:ensure",
        run_after=datetime.now(UTC),
    )
