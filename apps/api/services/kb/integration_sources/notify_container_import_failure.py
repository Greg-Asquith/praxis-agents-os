# apps/api/services/kb/integration_sources/notify_container_import_failure.py

"""Report a container import whose job failed for good."""

from sqlalchemy.ext.asyncio import AsyncSession

from models.jobs import Job
from services.kb.integration_sources.domain import (
    SYNCED_CONTAINER_READY,
    ContainerImportOutcome,
)
from services.kb.integration_sources.utils import (
    notify_container_import_outcome,
    notify_container_sync_paused,
    record_synced_container_check,
)
from services.kb.schemas import KBIntegrationContainerImportJob


async def notify_container_import_failure(db: AsyncSession, job: Job) -> None:
    """Tells the actor to import again; documents the walk already created stay.

    A failed check of a synced container is recorded on it, and notifies only when the
    container was working before.
    """
    payload = KBIntegrationContainerImportJob.model_validate(job.payload)
    synced, previous_status = await record_synced_container_check(
        db, payload.synced_container_id, status="failed"
    )
    if payload.membership_id is not None:
        await notify_container_import_outcome(
            db, job=job, outcome=ContainerImportOutcome(stop_reason="failed")
        )
    elif synced is not None and previous_status == SYNCED_CONTAINER_READY:
        await notify_container_sync_paused(db, job=job, reason="failed")
