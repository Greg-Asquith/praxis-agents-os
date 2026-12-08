# apps/api/services/brand_kits/delete_master_brand_kit.py

"""Delete the deployment's master kit. Super admins only."""

from fastapi import Request

from core.database import maintenance_async_db_session
from core.exceptions.general import NotFoundError
from models.user import User
from services.audit_events import AuditAction, AuditResourceType
from services.audit_events.workspace_events import record_workspace_audit_event
from services.brand_kits.utils import get_master_brand_kit
from utils.content import ContentScope


async def delete_master_brand_kit(*, request: Request, actor: User) -> None:
    async with maintenance_async_db_session() as maintenance_db:
        kit = await get_master_brand_kit(maintenance_db, lock=True)
        if kit is None:
            raise NotFoundError("There is no master Brand Kit", resource_type="brand_kit")
        await record_workspace_audit_event(
            maintenance_db,
            request=request,
            workspace_id=None,
            action=AuditAction.DELETE,
            resource_type=AuditResourceType.BRAND_KIT,
            resource_id=kit.id,
            actor=actor,
            details={"scope": ContentScope.PLATFORM.value, "brand_kit_name": kit.name},
        )
        await maintenance_db.delete(kit)
