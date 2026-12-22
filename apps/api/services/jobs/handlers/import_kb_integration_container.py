# apps/api/services/jobs/handlers/import_kb_integration_container.py

"""Job adapter for importing an integration container into the Knowledge Base."""

from sqlalchemy.ext.asyncio import AsyncSession

from models.jobs import Job
from services.jobs.registry import job_handler
from services.kb.integration_sources import (
    import_integration_container,
    notify_container_import_failure,
)
from services.kb.integration_sources.domain import KB_IMPORT_CONTAINER_JOB_KIND


# One attempt: a rerun by the person skips what exists, so it continues where this stopped.
@job_handler(
    kind=KB_IMPORT_CONTAINER_JOB_KIND,
    timeout=600.0,
    max_attempts=1,
    on_final_failure=notify_container_import_failure,
    prompt=True,
    long_running=True,
)
async def handle_import_kb_integration_container(db: AsyncSession, job: Job) -> None:
    """Imports the container named in the job payload."""
    await import_integration_container(db, job)
