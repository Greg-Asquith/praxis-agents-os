# apps/api/routes/brand_kits/platform/save_master_brand_kit.py

"""Route for creating or replacing the master Brand Kit."""

from fastapi import APIRouter, Request

from core.dependencies import CurrentUserDep
from services.brand_kits import save_master_brand_kit as save_service
from services.brand_kits.schemas import BrandKitCreateRequest, BrandKitRead

router = APIRouter()


@router.put("/platform")
async def save_master_brand_kit(
    request: Request, actor: CurrentUserDep, payload: BrandKitCreateRequest
) -> BrandKitRead:
    return await save_service(request=request, actor=actor, payload=payload)
