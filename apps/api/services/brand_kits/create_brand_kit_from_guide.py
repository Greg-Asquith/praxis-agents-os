# apps/api/services/brand_kits/create_brand_kit_from_guide.py

"""Create a draft Brand Kit and queue reading its brand guide into it."""

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.files import File, FileRevision
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.brand_kits.create_brand_kit import create_brand_kit
from services.brand_kits.schemas import (
    BrandKitCreateRequest,
    BrandKitFromGuideRequest,
    BrandKitRead,
)
from services.brand_kits.utils import (
    EXTRACT_BRAND_KIT_JOB_KIND,
    get_workspace_brand_kit,
    require_brand_kit_editor,
    require_readable_guide,
)
from services.jobs.enqueue_job import enqueue_job
from utils.content import ContentScope


async def create_brand_kit_from_guide(
    db: AsyncSession,
    *,
    request: Request,
    actor: User,
    workspace: Workspace,
    membership: WorkspaceMembership,
    payload: BrandKitFromGuideRequest,
) -> BrandKitRead:
    require_brand_kit_editor(membership)
    revision = await db.scalar(
        select(FileRevision)
        .join(File, File.current_revision_id == FileRevision.id)
        .where(
            File.id == payload.file_id,
            File.scope == ContentScope.WORKSPACE,
            File.workspace_id == workspace.id,
            File.deleted.is_(False),
        )
    )
    if revision is None:
        raise AppValidationError(
            "The brand guide must be one of this workspace's Files", field="file_id"
        )
    # Refused here, so a guide the model can't read never becomes a kit stuck reading.
    require_readable_guide(revision)

    created = await create_brand_kit(
        db,
        request=request,
        actor=actor,
        workspace=workspace,
        membership=membership,
        payload=BrandKitCreateRequest(name=payload.name, source_file_id=payload.file_id),
    )
    kit = await get_workspace_brand_kit(db, workspace_id=workspace.id, kit_id=created.id)
    kit.extraction_status = "reading"
    await db.flush([kit])
    await enqueue_job(
        db,
        kind=EXTRACT_BRAND_KIT_JOB_KIND,
        workspace_id=workspace.id,
        subject_type="brand_kit",
        subject_id=kit.id,
        payload={"revision_id": str(revision.id)},
        initiated_by_user_id=actor.id,
    )
    return created.model_copy(update={"extraction_status": "reading"})
