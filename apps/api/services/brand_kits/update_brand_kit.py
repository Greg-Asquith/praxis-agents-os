# apps/api/services/brand_kits/update_brand_kit.py

"""Update one of the workspace's Brand Kits."""

from uuid import UUID

from fastapi import Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.audit_events import AuditAction, AuditResourceType
from services.audit_events.workspace_events import record_workspace_audit_event
from services.brand_kits.schemas import BrandKitRead, BrandKitUpdateRequest
from services.brand_kits.utils import (
    apply_brand_kit_update,
    brand_kit_name_conflict,
    brand_kit_reads,
    get_workspace_brand_kit,
    require_brand_kit_editor,
)


async def update_brand_kit(
    db: AsyncSession,
    *,
    request: Request,
    actor: User,
    workspace: Workspace,
    membership: WorkspaceMembership,
    kit_id: UUID,
    payload: BrandKitUpdateRequest,
) -> BrandKitRead:
    require_brand_kit_editor(membership)
    kit = await get_workspace_brand_kit(db, workspace_id=workspace.id, kit_id=kit_id, lock=True)
    try:
        async with db.begin_nested():
            changed_fields = await apply_brand_kit_update(db, kit=kit, actor=actor, payload=payload)
    except IntegrityError as exc:
        conflict = brand_kit_name_conflict(exc)
        if conflict is not None:
            raise conflict from exc
        raise
    if changed_fields:
        await record_workspace_audit_event(
            db,
            request=request,
            workspace_id=workspace.id,
            action=AuditAction.UPDATE,
            resource_type=AuditResourceType.BRAND_KIT,
            resource_id=kit.id,
            actor=actor,
            details={"brand_kit_name": kit.name, "changed_fields": changed_fields},
        )
    await db.refresh(kit)
    return (await brand_kit_reads(db, [kit], can_edit=True))[0]
