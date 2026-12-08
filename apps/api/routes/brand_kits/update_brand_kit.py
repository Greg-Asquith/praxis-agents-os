# apps/api/routes/brand_kits/update_brand_kit.py

"""Route for updating a Brand Kit."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, Request

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep
from services.brand_kits import update_brand_kit as update_service
from services.brand_kits.schemas import BrandKitRead, BrandKitUpdateRequest

router = APIRouter()


@router.patch("/{kit_id}")
async def update_brand_kit(
    request: Request,
    kit_id: Annotated[UUID, Path()],
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
    payload: BrandKitUpdateRequest,
) -> BrandKitRead:
    workspace, membership = workspace_context
    return await update_service(
        db,
        request=request,
        actor=actor,
        workspace=workspace,
        membership=membership,
        kit_id=kit_id,
        payload=payload,
    )
