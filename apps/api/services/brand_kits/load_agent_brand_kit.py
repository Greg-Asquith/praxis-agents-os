# apps/api/services/brand_kits/load_agent_brand_kit.py

"""Load a confirmed kit as agents see it, with master kit logos copied into the workspace."""

import logging
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from models.brand_kit import BrandKit, BrandKitLogo, BrandKitLogoCopy
from models.files import File, FileFolder, FileRevision
from models.workspace import Workspace
from services.brand_kits.domain import AgentBrandKit, AgentBrandLogo, BrandKitChoice
from services.brand_kits.schemas import BrandColour, BrandFont, BrandRules, BrandVoice
from services.files.create_file_with_revision import create_file_with_revision
from services.files.folder_utils import folder_by_name
from services.files.revision_actor import FileRevisionActor
from services.files.set_processing_state_for_revision import set_processing_state_for_revision
from services.files.utils import file_revision_ref
from services.storage.factory import get_storage_provider
from utils.content import ContentScope

logger = logging.getLogger(__name__)

BRAND_KITS_FOLDER_NAME = "Brand Kits"


async def load_agent_brand_kit(
    db: AsyncSession, *, workspace: Workspace, choice: BrandKitChoice, user_id: UUID
) -> AgentBrandKit | None:
    """None when the kit is no longer a confirmed kit this workspace can use."""
    kit = await db.scalar(
        select(BrandKit).where(
            BrandKit.id == choice.id,
            BrandKit.status == "confirmed",
            (BrandKit.workspace_id == workspace.id)
            if not choice.is_master
            else (BrandKit.scope == ContentScope.PLATFORM),
        )
    )
    if kit is None:
        return None
    logos = (
        await _master_logos(db, workspace=workspace, kit_id=kit.id, user_id=user_id)
        if choice.is_master
        else await _workspace_logos(db, kit_id=kit.id)
    )
    return AgentBrandKit(
        id=kit.id,
        name=kit.name,
        is_master=choice.is_master,
        colours=[BrandColour.model_validate(colour) for colour in kit.colours],
        fonts=[BrandFont.model_validate(font) for font in kit.fonts],
        voice=BrandVoice.model_validate(kit.voice),
        rules=BrandRules.model_validate(kit.rules),
        imagery=kit.imagery or "",
        logos=logos,
    )


async def _workspace_logos(db: AsyncSession, *, kit_id: UUID) -> list[AgentBrandLogo]:
    rows = await db.execute(
        select(BrandKitLogo, File)
        .join(File, File.id == BrandKitLogo.file_id)
        .where(BrandKitLogo.kit_id == kit_id, File.deleted.is_(False))
        .order_by(BrandKitLogo.position)
    )
    return [
        AgentBrandLogo(file_id=file.id, name=file.name, variant=logo.variant, shape=logo.shape)
        for logo, file in rows
    ]


async def _master_logos(
    db: AsyncSession, *, workspace: Workspace, kit_id: UUID, user_id: UUID
) -> list[AgentBrandLogo]:
    """Creative tools take only the workspace's own Files, so each revision is copied once."""
    rows = await db.execute(
        select(BrandKitLogo, FileRevision, File)
        .join(FileRevision, FileRevision.id == BrandKitLogo.file_revision_id)
        .join(File, File.id == BrandKitLogo.file_id)
        .where(BrandKitLogo.kit_id == kit_id)
        .order_by(BrandKitLogo.position)
    )
    logos: list[AgentBrandLogo] = []
    for logo, revision, source in rows:
        try:
            copy = await _logo_copy(
                db, workspace=workspace, revision=revision, source=source, user_id=user_id
            )
        except Exception:
            # A logo that can't be copied is left out; the rest of the kit still applies.
            logger.exception(
                "Could not copy a master Brand Kit logo into the workspace",
                extra={"workspace_id": str(workspace.id), "revision_id": str(revision.id)},
            )
            continue
        logos.append(
            AgentBrandLogo(file_id=copy.id, name=copy.name, variant=logo.variant, shape=logo.shape)
        )
    return logos


async def _logo_copy(
    db: AsyncSession, *, workspace: Workspace, revision: FileRevision, source: File, user_id: UUID
) -> File:
    existing = await _existing_copy(db, workspace_id=workspace.id, revision_id=revision.id)
    if existing is not None:
        return existing
    content = await get_storage_provider().get_object(file_revision_ref(revision))
    try:
        async with db.begin_nested():
            # A person may have deleted an earlier copy; the next use makes a new one.
            await db.execute(
                delete(BrandKitLogoCopy).where(
                    BrandKitLogoCopy.workspace_id == workspace.id,
                    BrandKitLogoCopy.source_revision_id == revision.id,
                )
            )
            folder = await _brand_kits_folder(db, workspace_id=workspace.id, user_id=user_id)
            result = await create_file_with_revision(
                db,
                workspace=workspace,
                name=source.name,
                content=content,
                content_type=revision.content_type,
                extension=revision.extension,
                actor=FileRevisionActor(user_id=user_id),
                resolved_folder=folder,
            )
            await set_processing_state_for_revision(
                db, file=result.file, revision=result.revision, initiated_by_user_id=user_id
            )
            db.add(
                BrandKitLogoCopy(
                    workspace_id=workspace.id,
                    source_revision_id=revision.id,
                    file_id=result.file.id,
                )
            )
            await db.flush()
    except IntegrityError:
        # Another run copied it first.
        existing = await _existing_copy(db, workspace_id=workspace.id, revision_id=revision.id)
        if existing is None:
            raise
        return existing
    return result.file


async def _existing_copy(db: AsyncSession, *, workspace_id: UUID, revision_id: UUID) -> File | None:
    return await db.scalar(
        select(File)
        .join(BrandKitLogoCopy, BrandKitLogoCopy.file_id == File.id)
        .where(
            BrandKitLogoCopy.workspace_id == workspace_id,
            BrandKitLogoCopy.source_revision_id == revision_id,
            File.deleted.is_(False),
        )
    )


async def _brand_kits_folder(db: AsyncSession, *, workspace_id: UUID, user_id: UUID) -> FileFolder:
    folder = await folder_by_name(db, workspace_id=workspace_id, name=BRAND_KITS_FOLDER_NAME)
    if folder is not None:
        return folder
    folder = FileFolder(
        workspace_id=workspace_id, name=BRAND_KITS_FOLDER_NAME, created_by_user_id=user_id
    )
    db.add(folder)
    await db.flush([folder])
    return folder
