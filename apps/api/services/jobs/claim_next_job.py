# apps/api/services/jobs/claim_next_job.py

"""Claim one due background job in its own transaction."""

from collections.abc import Collection
from uuid import UUID

from core.database import get_maintenance_async_db_session_factory
from core.settings import settings
from services.jobs.claim_jobs import claim_jobs


async def claim_next_job(
    *, owner_instance_id: str, kinds: Collection[str] | None = None
) -> tuple[UUID, UUID] | None:
    """Returns the claimed job's ID and lease token, or None when nothing is due."""
    session_factory = get_maintenance_async_db_session_factory()
    async with session_factory() as db:
        claimed = await claim_jobs(
            db,
            owner_instance_id=owner_instance_id,
            batch_size=1,
            lock_ttl_seconds=settings.JOBS_LOCK_TTL_SECONDS,
            kinds=kinds,
        )
        result = (claimed[0].id, claimed[0].lease_token) if claimed else None
        await db.commit()
        return result
