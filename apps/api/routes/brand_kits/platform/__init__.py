# apps/api/routes/brand_kits/platform/__init__.py

"""Master Brand Kit routes, for super admins."""

from fastapi import APIRouter, Depends

from core.dependencies import require_super_admin
from routes.brand_kits.platform.delete_master_brand_kit import router as delete_router
from routes.brand_kits.platform.get_master_brand_kit import router as get_router
from routes.brand_kits.platform.save_master_brand_kit import router as save_router

router = APIRouter(dependencies=[Depends(require_super_admin)])
router.include_router(get_router)
router.include_router(save_router)
router.include_router(delete_router)
