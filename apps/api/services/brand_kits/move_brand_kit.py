# apps/api/services/brand_kits/move_brand_kit.py

"""Move a Brand Kit to another workspace, with copies of its logo and guide Files."""

from uuid import UUID

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import maintenance_async_db_session
from core.exceptions.auth import AuthorizationError
from core.exceptions.general import AppValidationError
from models.agent import AgentSchedule
from models.brand_kit import BrandKit, BrandKitLogo
from models.conversation import Conversation
from models.files import File, FileRevision
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.audit_events import AuditAction, AuditResourceType
from services.audit_events.workspace_events import record_workspace_audit_event
from services.brand_kits.schemas import BrandKitMoveRequest, BrandKitRead
from services.brand_kits.utils import (
    brand_kit_reads,
    get_workspace_brand_kit,
    name_taken_error,
    require_not_reading,
)
from services.files.create_file_with_revision import create_file_with_revision
from services.files.revision_actor import FileRevisionActor
from services.files.set_processing_state_for_revision import set_processing_state_for_revision
from services.files.utils import file_revision_ref
from services.storage.factory import get_storage_provider
from services.workspaces.utils import MANAGER_ROLES


async def move_brand_kit(
    db: AsyncSession,
    *,
    request: Request,
    actor: User,
    workspace: Workspace,
    kit_id: UUID,
    payload: BrandKitMoveRequest,
) -> BrandKitRead:
    """Runs as maintenance, because a tenant session sees one workspace at a time.

    The originals stay in the old workspace as ordinary Files.
    """
    if payload.workspace_id == workspace.id:
        raise AppValidationError("Choose a different workspace", field="workspace_id")
    await get_workspace_brand_kit(db, workspace_id=workspace.id, kit_id=kit_id)
    await db.commit()

    async with maintenance_async_db_session() as maintenance_db:
        # Both checks run on live, locked memberships, after the tenant lookup.
        await _require_manager(maintenance_db, actor=actor, workspace_id=workspace.id)
        target = await _require_manager(
            maintenance_db, actor=actor, workspace_id=payload.workspace_id
        )
        kit = await get_workspace_brand_kit(
            maintenance_db, workspace_id=workspace.id, kit_id=kit_id, lock=True
        )
        require_not_reading(kit)
        if await maintenance_db.scalar(
            select(BrandKit.id).where(BrandKit.workspace_id == target.id, BrandKit.name == kit.name)
        ):
            raise name_taken_error()

        logos = (
            await maintenance_db.scalars(select(BrandKitLogo).where(BrandKitLogo.kit_id == kit.id))
        ).all()
        for logo in logos:
            copy = await _copy_revision(
                maintenance_db, revision_id=logo.file_revision_id, target=target, actor=actor
            )
            logo.file_id, logo.file_revision_id = copy.file_id, copy.id
            logo.workspace_id = target.id
        if kit.source_file_id is not None:
            kit.source_file_id = await _copy_current(
                maintenance_db, file_id=kit.source_file_id, target=target, actor=actor
            )
        kit.workspace_id = target.id
        kit.updated_by_user_id = actor.id
        # Conversations and schedules in the old workspace lose the kit.
        for model in (Conversation, AgentSchedule):
            await maintenance_db.execute(
                update(model).where(model.brand_kit_id == kit.id).values(brand_kit_id=None)
            )
        await maintenance_db.flush()

        for workspace_id, direction in ((workspace.id, "out"), (target.id, "in")):
            await record_workspace_audit_event(
                maintenance_db,
                request=request,
                workspace_id=workspace_id,
                action=AuditAction.UPDATE,
                resource_type=AuditResourceType.BRAND_KIT,
                resource_id=kit.id,
                actor=actor,
                details={
                    "operation": f"move_{direction}",
                    "brand_kit_name": kit.name,
                    "from_workspace_id": str(workspace.id),
                    "to_workspace_id": str(target.id),
                },
            )
        await maintenance_db.refresh(kit)
        reads = await brand_kit_reads(maintenance_db, [kit], can_edit=True)
    return reads[0]


async def _require_manager(db: AsyncSession, *, actor: User, workspace_id: UUID) -> Workspace:
    row = (
        await db.execute(
            select(WorkspaceMembership.role, Workspace)
            .join(Workspace, Workspace.id == WorkspaceMembership.workspace_id)
            .where(
                WorkspaceMembership.workspace_id == workspace_id,
                WorkspaceMembership.user_id == actor.id,
                WorkspaceMembership.deleted.is_(False),
                Workspace.deleted.is_(False),
                Workspace.status == "active",
            )
            .with_for_update(of=WorkspaceMembership)
        )
    ).one_or_none()
    if row is None or row.role not in MANAGER_ROLES:
        raise AuthorizationError(
            "You need to be an owner or admin of both workspaces to move a Brand Kit"
        )
    return row.Workspace


async def _copy_revision(
    db: AsyncSession, *, revision_id: UUID, target: Workspace, actor: User
) -> FileRevision:
    revision = await db.get(FileRevision, revision_id)
    file = await db.get(File, revision.file_id) if revision is not None else None
    if revision is None or file is None:
        raise AppValidationError("A File in this Brand Kit no longer exists", field="logos")
    content = await get_storage_provider().get_object(file_revision_ref(revision))
    result = await create_file_with_revision(
        db,
        workspace=target,
        name=file.name,
        content=content,
        content_type=revision.content_type,
        extension=revision.extension,
        actor=FileRevisionActor(user_id=actor.id),
    )
    await set_processing_state_for_revision(
        db, file=result.file, revision=result.revision, initiated_by_user_id=actor.id
    )
    return result.revision


async def _copy_current(
    db: AsyncSession, *, file_id: UUID, target: Workspace, actor: User
) -> UUID | None:
    file = await db.get(File, file_id)
    if file is None or file.deleted or file.current_revision_id is None:
        return None
    copy = await _copy_revision(
        db, revision_id=file.current_revision_id, target=target, actor=actor
    )
    return copy.file_id
