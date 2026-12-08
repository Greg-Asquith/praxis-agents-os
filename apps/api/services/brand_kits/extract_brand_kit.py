# apps/api/services/brand_kits/extract_brand_kit.py

"""Job step that reads a kit's brand guide into its draft."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.brand_kit import BrandKit
from models.files import File, FileRevision
from models.jobs import Job
from services.brand_kits.read_brand_guide import read_brand_guide
from utils.content import ContentScope

GUIDE_GONE = "The brand guide was deleted before Praxis could read it."


async def extract_brand_kit(db: AsyncSession, job: Job) -> None:
    """Fills the draft once; a kit that was deleted or has stopped reading is left alone."""
    if await reading_brand_kit(db, job) is None:
        return
    guide = await _guide(db, job)
    if guide is None:
        await _finish(db, job, error=GUIDE_GONE)
        return
    file, revision = guide
    # Ends the read transaction, so no connection waits on the model call.
    await db.commit()
    try:
        draft = await read_brand_guide(
            file=file, revision=revision, kit_id=job.subject_id, user_id=job.initiated_by_user_id
        )
    except AppValidationError as exc:
        # The deployment's model changed since the guide was queued; retrying can't help.
        await _finish(db, job, error=exc.message)
        return
    kit = await reading_brand_kit(db, job, lock=True)
    if kit is None:
        return
    kit.colours = [colour.model_dump() for colour in draft.colours]
    kit.fonts = [font.model_dump() for font in draft.fonts]
    kit.voice = draft.voice.model_dump()
    kit.rules = draft.rules.model_dump()
    kit.imagery = draft.imagery or None
    kit.guide_logos = [logo.model_dump() for logo in draft.logos]
    kit.extraction_status = None
    kit.extraction_error = None
    await db.flush([kit])


async def reading_brand_kit(db: AsyncSession, job: Job, *, lock: bool = False) -> BrandKit | None:
    """The job's kit while it still waits for its guide to be read."""
    if job.workspace_id is None or job.subject_id is None:
        return None
    statement = select(BrandKit).where(
        BrandKit.id == job.subject_id,
        BrandKit.scope == ContentScope.WORKSPACE,
        BrandKit.workspace_id == job.workspace_id,
        BrandKit.extraction_status == "reading",
    )
    if lock:
        statement = statement.with_for_update()
    return await db.scalar(statement)


async def _guide(db: AsyncSession, job: Job) -> tuple[File, FileRevision] | None:
    try:
        revision_id = UUID(str((job.payload or {}).get("revision_id")))
    except ValueError:
        return None
    row = (
        await db.execute(
            select(File, FileRevision)
            .join(FileRevision, FileRevision.file_id == File.id)
            .where(
                FileRevision.id == revision_id,
                File.scope == ContentScope.WORKSPACE,
                File.workspace_id == job.workspace_id,
                File.deleted.is_(False),
            )
        )
    ).first()
    return (row[0], row[1]) if row is not None else None


async def _finish(db: AsyncSession, job: Job, *, error: str) -> None:
    kit = await reading_brand_kit(db, job, lock=True)
    if kit is not None:
        kit.extraction_status = "failed"
        kit.extraction_error = error
        await db.flush([kit])
