# apps/api/routes/home/__init__.py

"""Home route registry."""

from fastapi import APIRouter, Depends

from core.dependencies import require_read
from routes.home.add_widget import router as add_widget_router
from routes.home.get_widget_data import router as get_widget_data_router
from routes.home.list_widgets import router as list_widgets_router
from routes.home.reset_widgets import router as reset_widgets_router
from routes.home.set_default_widgets import router as set_default_widgets_router
from routes.home.set_widgets import router as set_widgets_router

router = APIRouter(prefix="/home", tags=["home"], dependencies=[Depends(require_read)])
router.include_router(list_widgets_router)
router.include_router(set_widgets_router)
router.include_router(set_default_widgets_router)
router.include_router(add_widget_router)
router.include_router(reset_widgets_router)
router.include_router(get_widget_data_router)

__all__ = ["router"]
