# apps/api/services/brand_kits/get_brand_kit.py

"""Read one of the workspace's Brand Kits."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from models.workspace import Workspace, WorkspaceMembership
from services.brand_kits.schemas import BrandKitRead
from services.brand_kits.utils import brand_kit_reads, get_workspace_brand_kit
from services.workspaces.utils import EDITOR_ROLES


async def get_brand_kit(
    db: AsyncSession, *, workspace: Workspace, membership: WorkspaceMembership, kit_id: UUID
) -> BrandKitRead:
    kit = await get_workspace_brand_kit(db, workspace_id=workspace.id, kit_id=kit_id)
    reads = await brand_kit_reads(db, [kit], can_edit=membership.role in EDITOR_ROLES)
    return reads[0]
