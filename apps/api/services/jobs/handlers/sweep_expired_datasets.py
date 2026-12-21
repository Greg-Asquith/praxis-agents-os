# apps/api/services/jobs/handlers/sweep_expired_datasets.py

"""Job adapter that deletes expired conversation datasets."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.settings import settings
from models.jobs import Job
from services.datasets.sweep_expired_datasets import sweep_expired_datasets
from services.jobs.domain import IN_FLIGHT_JOB_STATUSES
from services.jobs.registry import job_handler

SWEEP_EXPIRED_DATASETS_KIND = "datasets.sweep_expired"


@job_handler(kind=SWEEP_EXPIRED_DATASETS_KIND, timeout=300.0)
async def sweep_expired_datasets_job(db: AsyncSession, job: Job) -> None:
    """Deletes expired datasets and schedules the next sweep."""
    now = datetime.now(UTC)
    await sweep_expired_datasets(db, now=now)

    from services.jobs.enqueue_job import enqueue_job

    await enqueue_job(
        db,
        kind=SWEEP_EXPIRED_DATASETS_KIND,
        payload={"scheduled_by_job_id": str(job.id)},
        content_hash=f"sweep-datasets:{job.id}",
        run_after=now + timedelta(seconds=settings.JOBS_SWEEP_INTERVAL_SECONDS),
    )


async def ensure_datasets_sweep_job(db: AsyncSession) -> Job:
    """Ensures at least one dataset retention sweep is pending or running."""
    existing = await db.scalar(
        select(Job).where(
            Job.kind == SWEEP_EXPIRED_DATASETS_KIND,
            Job.status.in_(IN_FLIGHT_JOB_STATUSES),
        )
    )
    if existing is not None:
        return existing

    from services.jobs.enqueue_job import enqueue_job

    return await enqueue_job(
        db,
        kind=SWEEP_EXPIRED_DATASETS_KIND,
        content_hash="sweep-datasets:ensure",
        run_after=datetime.now(UTC),
    )
