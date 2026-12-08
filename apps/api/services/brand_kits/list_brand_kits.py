# apps/api/services/brand_kits/list_brand_kits.py

"""List the workspace's Brand Kits and the deployment's confirmed master kit."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.brand_kit import BrandKit
from models.workspace import Workspace, WorkspaceMembership
from services.brand_kits.schemas import BrandKitListResponse
from services.brand_kits.utils import brand_kit_reads, get_master_brand_kit
from services.workspaces.utils import EDITOR_ROLES
from utils.content import ContentScope


async def list_brand_kits(
    db: AsyncSession, *, workspace: Workspace, membership: WorkspaceMembership
) -> BrandKitListResponse:
    kits = (
        await db.scalars(
            select(BrandKit)
            .where(BrandKit.scope == ContentScope.WORKSPACE, BrandKit.workspace_id == workspace.id)
            .order_by(BrandKit.name)
        )
    ).all()
    master = await get_master_brand_kit(db)
    # Row-level security hides a draft master too; this keeps the rule visible here.
    master_reads = await brand_kit_reads(
        db, [master] if master is not None and master.status == "confirmed" else [], can_edit=False
    )
    return BrandKitListResponse(
        master=master_reads[0] if master_reads else None,
        kits=await brand_kit_reads(db, kits, can_edit=membership.role in EDITOR_ROLES),
    )
