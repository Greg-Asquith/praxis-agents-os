# apps/api/services/brand_kits/create_brand_kit.py

"""Create a Brand Kit in the workspace."""

from fastapi import Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from models.brand_kit import BrandKit
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.audit_events import AuditAction, AuditResourceType
from services.audit_events.workspace_events import record_workspace_audit_event
from services.brand_kits.schemas import BrandKitCreateRequest, BrandKitRead
from services.brand_kits.utils import (
    brand_kit_name_conflict,
    brand_kit_reads,
    content_columns,
    replace_logos,
    require_brand_kit_capacity,
    require_brand_kit_editor,
    require_source_file,
)
from utils.content import ContentScope


async def create_brand_kit(
    db: AsyncSession,
    *,
    request: Request,
    actor: User,
    workspace: Workspace,
    membership: WorkspaceMembership,
    payload: BrandKitCreateRequest,
) -> BrandKitRead:
    require_brand_kit_editor(membership)
    await require_brand_kit_capacity(db, workspace_id=workspace.id)
    if payload.source_file_id is not None:
        await require_source_file(
            db,
            file_id=payload.source_file_id,
            scope=ContentScope.WORKSPACE,
            workspace_id=workspace.id,
        )

    kit = BrandKit(
        scope=ContentScope.WORKSPACE,
        workspace_id=workspace.id,
        name=payload.name,
        status=payload.status,
        source_file_id=payload.source_file_id,
        created_by_user_id=actor.id,
        updated_by_user_id=actor.id,
        **content_columns(payload),
    )
    # One savepoint, so a refused logo leaves no kit behind.
    try:
        async with db.begin_nested():
            db.add(kit)
            await db.flush([kit])
            await replace_logos(db, kit=kit, logos=payload.logos)
    except IntegrityError as exc:
        conflict = brand_kit_name_conflict(exc)
        if conflict is not None:
            raise conflict from exc
        raise

    await record_workspace_audit_event(
        db,
        request=request,
        workspace_id=workspace.id,
        action=AuditAction.CREATE,
        resource_type=AuditResourceType.BRAND_KIT,
        resource_id=kit.id,
        actor=actor,
        details={"brand_kit_name": kit.name, "status": kit.status},
    )
    await db.refresh(kit)
    return (await brand_kit_reads(db, [kit], can_edit=True))[0]
