# apps/api/routes/brand_kits/create_brand_kit.py

"""Route for creating a Brand Kit."""

from fastapi import APIRouter, Request, status

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep
from services.brand_kits import create_brand_kit as create_service
from services.brand_kits.schemas import BrandKitCreateRequest, BrandKitRead

router = APIRouter()


@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_brand_kit(
    request: Request,
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
    payload: BrandKitCreateRequest,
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
