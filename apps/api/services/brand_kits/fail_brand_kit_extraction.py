# apps/api/services/brand_kits/fail_brand_kit_extraction.py

"""Marks a kit's guide as unread once its extraction job has failed for good."""

from sqlalchemy.ext.asyncio import AsyncSession

from models.jobs import Job
from services.brand_kits.utils import reading_brand_kit

READ_FAILED = (
    "Praxis couldn't read this brand guide. Fill in the kit by hand, or delete it and try again."
)


async def fail_brand_kit_extraction(
    db: AsyncSession, job: Job, *, error: str = READ_FAILED
) -> None:
    kit = await reading_brand_kit(db, job, lock=True)
    if kit is None:
        return
    kit.extraction_status = "failed"
    kit.extraction_error = error
    await db.flush([kit])
