# apps/api/routes/brand_kits/__init__.py

"""Brand Kit routes."""

from fastapi import APIRouter

from routes.brand_kits.create_brand_kit import router as create_router
from routes.brand_kits.create_brand_kit_from_guide import router as create_from_guide_router
from routes.brand_kits.delete_brand_kit import router as delete_router
from routes.brand_kits.get_brand_kit import router as get_router
from routes.brand_kits.list_brand_kits import router as list_router
from routes.brand_kits.move_brand_kit import router as move_router
from routes.brand_kits.platform import router as platform_router
from routes.brand_kits.update_brand_kit import router as update_router

router = APIRouter(prefix="/brand-kits", tags=["brand-kits"])
# Before the kit ID routes, so /platform never parses as a kit ID.
router.include_router(platform_router)
router.include_router(list_router)
router.include_router(create_router)
router.include_router(create_from_guide_router)
router.include_router(get_router)
router.include_router(update_router)
router.include_router(delete_router)
router.include_router(move_router)
