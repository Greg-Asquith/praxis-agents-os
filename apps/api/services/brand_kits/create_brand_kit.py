# apps/api/services/brand_kits/create_brand_kit.py

"""Create a Brand Kit in the workspace."""

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.brand_kits.schemas import BrandKitCreateRequest, BrandKitRead
from services.brand_kits.utils import add_brand_kit, brand_kit_reads, require_brand_kit_editor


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
    kit = await add_brand_kit(
        db, request=request, actor=actor, workspace=workspace, payload=payload
    )
    return (await brand_kit_reads(db, [kit], can_edit=True))[0]
