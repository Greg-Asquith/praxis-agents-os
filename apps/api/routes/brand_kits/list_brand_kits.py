# apps/api/routes/brand_kits/list_brand_kits.py

"""Route for listing the workspace's Brand Kits and the master kit."""

from fastapi import APIRouter

from core.dependencies import AsyncDbSessionDep, CurrentWorkspaceDep
from services.brand_kits import list_brand_kits as list_service
from services.brand_kits.schemas import BrandKitListResponse

router = APIRouter()


@router.get("/")
async def list_brand_kits(
    db: AsyncDbSessionDep, workspace_context: CurrentWorkspaceDep
) -> BrandKitListResponse:
    workspace, membership = workspace_context
    return await list_service(db, workspace=workspace, membership=membership)
