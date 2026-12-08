# apps/api/services/brand_kits/delete_brand_kit.py

"""Delete one of the workspace's Brand Kits. Its logo and guide Files stay."""

from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.audit_events import AuditAction, AuditResourceType
from services.audit_events.workspace_events import record_workspace_audit_event
from services.brand_kits.utils import get_workspace_brand_kit, require_brand_kit_editor


async def delete_brand_kit(
    db: AsyncSession,
    *,
    request: Request,
    actor: User,
    workspace: Workspace,
    membership: WorkspaceMembership,
    kit_id: UUID,
) -> None:
    require_brand_kit_editor(membership)
    kit = await get_workspace_brand_kit(db, workspace_id=workspace.id, kit_id=kit_id, lock=True)
    await record_workspace_audit_event(
        db,
        request=request,
        workspace_id=workspace.id,
        action=AuditAction.DELETE,
        resource_type=AuditResourceType.BRAND_KIT,
        resource_id=kit.id,
        actor=actor,
        details={"brand_kit_name": kit.name},
    )
    await db.delete(kit)
    await db.flush()
