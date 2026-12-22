# apps/api/services/jobs/claim_next_job.py

"""Claim one due background job in its own transaction."""

from collections.abc import Collection
from dataclasses import dataclass
from uuid import UUID

from core.database import get_maintenance_async_db_session_factory
from core.settings import settings
from services.jobs.claim_jobs import claim_jobs


@dataclass(frozen=True)
class ClaimedJob:
    job_id: UUID
    lease_token: UUID
    kind: str


async def claim_next_job(
    *, owner_instance_id: str, kinds: Collection[str] | None = None
) -> ClaimedJob | None:
    """Returns the claimed job, or None when nothing is due."""
    session_factory = get_maintenance_async_db_session_factory()
    async with session_factory() as db:
        claimed = await claim_jobs(
            db,
            owner_instance_id=owner_instance_id,
            batch_size=1,
            lock_ttl_seconds=settings.JOBS_LOCK_TTL_SECONDS,
            kinds=kinds,
        )
        result = (
            ClaimedJob(claimed[0].id, claimed[0].lease_token, claimed[0].kind) if claimed else None
        )
        await db.commit()
        return result
