# apps/api/routes/brand_kits/platform/get_master_brand_kit.py

"""Route for reading the master Brand Kit, draft or confirmed."""

from fastapi import APIRouter

from services.brand_kits import get_master_brand_kit_for_admin
from services.brand_kits.schemas import BrandKitRead

router = APIRouter()


@router.get("/platform")
async def get_master_brand_kit() -> BrandKitRead | None:
    return await get_master_brand_kit_for_admin()
