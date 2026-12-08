# apps/api/routes/brand_kits/delete_brand_kit.py

"""Route for deleting a Brand Kit."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, Request, status

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep
from services.brand_kits import delete_brand_kit as delete_service

router = APIRouter()


@router.delete("/{kit_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_brand_kit(
    request: Request,
    kit_id: Annotated[UUID, Path()],
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> None:
    workspace, membership = workspace_context
    await delete_service(
        db, request=request, actor=actor, workspace=workspace, membership=membership, kit_id=kit_id
    )
