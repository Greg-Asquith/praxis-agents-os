# apps/api/services/kb/integration_sources/notify_container_import_failure.py

"""Report a container import whose job failed for good."""

from sqlalchemy.ext.asyncio import AsyncSession

from models.jobs import Job
from services.kb.integration_sources.domain import ContainerImportOutcome
from services.kb.integration_sources.utils import notify_container_import_outcome


async def notify_container_import_failure(db: AsyncSession, job: Job) -> None:
    """Tells the actor to import again; documents the walk already created stay."""
    await notify_container_import_outcome(
        db, job=job, outcome=ContainerImportOutcome(stop_reason="failed")
    )
