# apps/api/routes/artifacts/__init__.py

"""Artifact management route registry."""

from fastapi import APIRouter, Depends

from core.dependencies import require_read
from routes.artifacts.copy_artifact import router as copy_artifact_router
from routes.artifacts.create_share import router as create_share_router
from routes.artifacts.create_view_url import router as create_view_url_router
from routes.artifacts.get_artifact import router as get_artifact_router
from routes.artifacts.get_artifact_action import router as get_artifact_action_router
from routes.artifacts.get_artifact_data import router as get_artifact_data_router
from routes.artifacts.get_version_content import router as get_version_content_router
from routes.artifacts.list_artifacts import router as list_artifacts_router
from routes.artifacts.list_shares import router as list_shares_router
from routes.artifacts.platform import router as platform_router
from routes.artifacts.restore_version import router as restore_version_router
from routes.artifacts.revoke_share import router as revoke_share_router
from routes.artifacts.run_artifact_action import router as run_artifact_action_router
from routes.artifacts.run_artifact_model_call import router as run_artifact_model_call_router
from routes.artifacts.update_artifact import router as update_artifact_router

router = APIRouter(
    prefix="/artifacts",
    tags=["artifacts"],
    dependencies=[Depends(require_read)],
)
router.include_router(platform_router)
router.include_router(copy_artifact_router)
router.include_router(list_artifacts_router)
router.include_router(get_version_content_router)
router.include_router(create_view_url_router)
router.include_router(create_share_router)
router.include_router(list_shares_router)
router.include_router(revoke_share_router)
router.include_router(get_artifact_data_router)
router.include_router(run_artifact_action_router)
router.include_router(get_artifact_action_router)
router.include_router(run_artifact_model_call_router)
router.include_router(update_artifact_router)
router.include_router(restore_version_router)
router.include_router(get_artifact_router)

__all__ = ["router"]
