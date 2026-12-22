# apps/api/services/jobs/handlers/extract_brand_kit.py

"""Job adapter for reading a brand guide into a draft Brand Kit."""

from sqlalchemy.ext.asyncio import AsyncSession

from models.jobs import Job
from services.brand_kits.extract_brand_kit import extract_brand_kit
from services.brand_kits.fail_brand_kit_extraction import fail_brand_kit_extraction
from services.brand_kits.utils import EXTRACT_BRAND_KIT_JOB_KIND
from services.jobs.registry import job_handler


# One more attempt after a model or network failure; a long guide can take minutes to read.
@job_handler(
    kind=EXTRACT_BRAND_KIT_JOB_KIND,
    timeout=600.0,
    max_attempts=2,
    on_final_failure=fail_brand_kit_extraction,
    prompt=True,
    long_running=True,
)
async def handle_extract_brand_kit(db: AsyncSession, job: Job) -> None:
    await extract_brand_kit(db, job)
