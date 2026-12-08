# apps/api/routes/brand_kits/move_brand_kit.py

"""Route for moving a Brand Kit to another workspace."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, Request

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep
from services.brand_kits import move_brand_kit as move_service
from services.brand_kits.schemas import BrandKitMoveRequest, BrandKitRead

router = APIRouter()


@router.post("/{kit_id}/move")
async def move_brand_kit(
    request: Request,
    kit_id: Annotated[UUID, Path()],
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
    payload: BrandKitMoveRequest,
) -> BrandKitRead:
    workspace, _membership = workspace_context
    return await move_service(
        db, request=request, actor=actor, workspace=workspace, kit_id=kit_id, payload=payload
    )
