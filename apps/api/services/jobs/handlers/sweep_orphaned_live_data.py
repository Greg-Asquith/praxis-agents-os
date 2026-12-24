# apps/api/services/jobs/handlers/sweep_orphaned_live_data.py

"""Job adapter that deletes saved widget data no widget shows any more."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from core.settings import settings
from models.jobs import Job
from services.artifacts.widgets.sweep_orphaned_live_data import sweep_orphaned_live_data
from services.jobs.handlers.retention import ensure_event_retention_sweep_job
from services.jobs.registry import job_handler

SWEEP_ORPHANED_LIVE_DATA_KIND = "artifacts.sweep_orphaned_live_data"


@job_handler(kind=SWEEP_ORPHANED_LIVE_DATA_KIND, timeout=120.0)
async def sweep_orphaned_live_data_job(db: AsyncSession, job: Job) -> None:
    """Deletes the orphaned rows and schedules the next sweep."""
    await sweep_orphaned_live_data(db)

    from services.jobs.enqueue_job import enqueue_job

    await enqueue_job(
        db,
        kind=SWEEP_ORPHANED_LIVE_DATA_KIND,
        payload={"scheduled_by_job_id": str(job.id)},
        content_hash=f"sweep-live-data:{job.id}",
        run_after=datetime.now(UTC) + timedelta(seconds=settings.JOBS_SWEEP_INTERVAL_SECONDS),
    )


async def ensure_live_data_sweep_job(db: AsyncSession) -> Job:
    """Ensures at least one sweep is pending or running."""
    return await ensure_event_retention_sweep_job(
        db, kind=SWEEP_ORPHANED_LIVE_DATA_KIND, content_hash="sweep-live-data:ensure"
    )
