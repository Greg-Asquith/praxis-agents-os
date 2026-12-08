# apps/api/routes/brand_kits/get_brand_kit.py

"""Route for reading one Brand Kit."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path

from core.dependencies import AsyncDbSessionDep, CurrentWorkspaceDep
from services.brand_kits import get_brand_kit as get_service
from services.brand_kits.schemas import BrandKitRead

router = APIRouter()


@router.get("/{kit_id}")
async def get_brand_kit(
    kit_id: Annotated[UUID, Path()], db: AsyncDbSessionDep, workspace_context: CurrentWorkspaceDep
) -> BrandKitRead:
    workspace, membership = workspace_context
    return await get_service(db, workspace=workspace, membership=membership, kit_id=kit_id)
