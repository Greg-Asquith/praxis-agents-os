# apps/api/routes/brand_kits/platform/delete_master_brand_kit.py

"""Route for deleting the master Brand Kit."""

from fastapi import APIRouter, Request, status

from core.dependencies import CurrentUserDep
from services.brand_kits import delete_master_brand_kit as delete_service

router = APIRouter()


@router.delete("/platform", status_code=status.HTTP_204_NO_CONTENT)
async def delete_master_brand_kit(request: Request, actor: CurrentUserDep) -> None:
    await delete_service(request=request, actor=actor)
