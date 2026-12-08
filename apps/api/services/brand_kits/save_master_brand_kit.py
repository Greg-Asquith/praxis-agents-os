# apps/api/services/brand_kits/save_master_brand_kit.py

"""Create or replace the deployment's master kit. Super admins only."""

from fastapi import Request
from sqlalchemy.exc import IntegrityError

from core.database import maintenance_async_db_session
from core.exceptions.general import ConflictError
from models.brand_kit import BrandKit
from models.user import User
from services.audit_events import AuditAction, AuditResourceType
from services.audit_events.workspace_events import record_workspace_audit_event
from services.brand_kits.schemas import (
    BrandKitRead,
    BrandKitUpdateRequest,
    MasterBrandKitRequest,
)
from services.brand_kits.utils import (
    apply_brand_kit_update,
    brand_kit_reads,
    get_master_brand_kit,
)
from utils.content import ContentScope


async def save_master_brand_kit(
    *, request: Request, actor: User, payload: MasterBrandKitRequest
) -> BrandKitRead:
    """Platform rows are written only through the maintenance role, after the route's check."""
    async with maintenance_async_db_session() as maintenance_db:
        kit = await get_master_brand_kit(maintenance_db, lock=True)
        action = AuditAction.UPDATE
        if kit is None:
            action = AuditAction.CREATE
            kit = BrandKit(
                scope=ContentScope.PLATFORM,
                workspace_id=None,
                name=payload.name,
                created_by_user_id=actor.id,
            )
            maintenance_db.add(kit)
            try:
                await maintenance_db.flush([kit])
            except IntegrityError as exc:
                # Two first saves at once: the second finds no row to lock.
                raise ConflictError(
                    "Someone else just set up the master kit. Reload and try again.",
                    conflicting_resource="brand_kit",
                ) from exc
        # Every field is set, so the whole kit is replaced.
        replacement = BrandKitUpdateRequest.model_validate(payload.model_dump())
        changed_fields = await apply_brand_kit_update(
            maintenance_db, kit=kit, actor=actor, payload=replacement
        )
        await record_workspace_audit_event(
            maintenance_db,
            request=request,
            workspace_id=None,
            action=action,
            resource_type=AuditResourceType.BRAND_KIT,
            resource_id=kit.id,
            actor=actor,
            details={
                "scope": ContentScope.PLATFORM.value,
                "brand_kit_name": kit.name,
                "changed_fields": changed_fields,
            },
        )
        await maintenance_db.refresh(kit)
        reads = await brand_kit_reads(maintenance_db, [kit], can_edit=True)
    return reads[0]
