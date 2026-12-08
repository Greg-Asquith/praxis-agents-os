# apps/api/services/brand_kits/move_brand_kit.py

"""Move a Brand Kit to another workspace, with copies of its logo and guide Files."""

from uuid import UUID

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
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
    brand_kit_name_conflict,
    brand_kit_reads,
    copy_revision_to_workspace,
    get_workspace_brand_kit,
    name_taken_error,
    require_brand_kit_capacity,
    require_not_reading,
)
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
        # Checked without the lock first, so a move that can't land copies nothing.
        await _require_room(maintenance_db, kit=kit, target=target, lock=False)

        logos = await maintenance_db.execute(
            select(BrandKitLogo, FileRevision, File)
            .join(FileRevision, FileRevision.id == BrandKitLogo.file_revision_id)
            .join(File, File.id == BrandKitLogo.file_id)
            .where(BrandKitLogo.kit_id == kit.id)
        )
        for logo, revision, file in logos.all():
            if file.deleted:
                # The kit already hides it; a copy would bring a deleted File back.
                await maintenance_db.delete(logo)
                continue
            copy = await copy_revision_to_workspace(
                maintenance_db,
                revision=revision,
                name=file.name,
                workspace=target,
                user_id=actor.id,
            )
            logo.file_id, logo.file_revision_id = copy.file.id, copy.revision.id
            logo.workspace_id = target.id
        kit.source_file_id = await _copy_guide(maintenance_db, kit=kit, target=target, actor=actor)
        # Locked only now, so the target workspace isn't held while the Files are copied.
        await _require_room(maintenance_db, kit=kit, target=target, lock=True)
        kit.workspace_id = target.id
        kit.updated_by_user_id = actor.id
        # Conversations and schedules in the old workspace lose the kit.
        for model in (Conversation, AgentSchedule):
            await maintenance_db.execute(
                update(model).where(model.brand_kit_id == kit.id).values(brand_kit_id=None)
            )
        try:
            await maintenance_db.flush()
        except IntegrityError as exc:
            # A rename in the target workspace doesn't take its lock.
            conflict = brand_kit_name_conflict(exc)
            if conflict is not None:
                raise conflict from exc
            raise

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


async def _require_room(db: AsyncSession, *, kit: BrandKit, target: Workspace, lock: bool) -> None:
    await require_brand_kit_capacity(db, workspace_id=target.id, lock=lock)
    if await db.scalar(
        select(BrandKit.id).where(BrandKit.workspace_id == target.id, BrandKit.name == kit.name)
    ):
        raise name_taken_error()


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


async def _copy_guide(
    db: AsyncSession, *, kit: BrandKit, target: Workspace, actor: User
) -> UUID | None:
    """Copies the guide's current revision; None when the kit has no live guide."""
    row = (
        await db.execute(
            select(File, FileRevision)
            .join(FileRevision, FileRevision.id == File.current_revision_id)
            .where(File.id == kit.source_file_id, File.deleted.is_(False))
        )
    ).first()
    if row is None:
        return None
    copy = await copy_revision_to_workspace(
        db, revision=row.FileRevision, name=row.File.name, workspace=target, user_id=actor.id
    )
    return copy.file.id
