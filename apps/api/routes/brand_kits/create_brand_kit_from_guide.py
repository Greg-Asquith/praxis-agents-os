# apps/api/routes/brand_kits/create_brand_kit_from_guide.py

"""Route for creating a draft Brand Kit from a brand guide."""

from fastapi import APIRouter, Request, status

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep
from services.brand_kits import create_brand_kit_from_guide as create_service
from services.brand_kits.schemas import BrandKitFromGuideRequest, BrandKitRead

router = APIRouter()


@router.post("/from-guide", status_code=status.HTTP_201_CREATED)
async def create_brand_kit_from_guide(
    request: Request,
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
    payload: BrandKitFromGuideRequest,
) -> BrandKitRead:
    workspace, membership = workspace_context
    return await create_service(
        db,
        request=request,
        actor=actor,
        workspace=workspace,
        membership=membership,
        payload=payload,
    )
