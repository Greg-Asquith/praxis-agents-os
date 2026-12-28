# apps/api/services/jobs/handlers/sweep_finished_artifact_runs.py

"""Job adapter that deletes the hidden conversations of Artifact runs that have ended."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from core.settings import settings
from models.jobs import Job
from services.artifacts.widgets.sweep_finished_artifact_runs import sweep_finished_artifact_runs
from services.jobs.handlers.retention import ensure_event_retention_sweep_job
from services.jobs.registry import job_handler

SWEEP_FINISHED_ARTIFACT_RUNS_KIND = "artifacts.sweep_finished_artifact_runs"


@job_handler(kind=SWEEP_FINISHED_ARTIFACT_RUNS_KIND, timeout=120.0)
async def sweep_finished_artifact_runs_job(db: AsyncSession, job: Job) -> None:
    """Deletes the conversations and schedules the next sweep."""
    await sweep_finished_artifact_runs(db)

    from services.jobs.enqueue_job import enqueue_job

    await enqueue_job(
        db,
        kind=SWEEP_FINISHED_ARTIFACT_RUNS_KIND,
        payload={"scheduled_by_job_id": str(job.id)},
        content_hash=f"sweep-artifact-runs:{job.id}",
        run_after=datetime.now(UTC) + timedelta(seconds=settings.JOBS_SWEEP_INTERVAL_SECONDS),
    )


async def ensure_artifact_runs_sweep_job(db: AsyncSession) -> Job:
    """Ensures at least one sweep is pending or running."""
    return await ensure_event_retention_sweep_job(
        db, kind=SWEEP_FINISHED_ARTIFACT_RUNS_KIND, content_hash="sweep-artifact-runs:ensure"
    )
