# apps/api/routes/kb/__init__.py

"""Knowledge-base route registry."""

from fastapi import APIRouter

from routes.kb.browse_integration_sources import router as browse_integration_sources_router
from routes.kb.create_document import router as create_document_router
from routes.kb.create_document_from_file import router as create_document_from_file_router
from routes.kb.create_document_from_integration import (
    router as create_document_from_integration_router,
)
from routes.kb.create_document_from_url import router as create_document_from_url_router
from routes.kb.create_documents_from_integration_container import (
    router as create_documents_from_integration_container_router,
)
from routes.kb.delete_document import router as delete_document_router
from routes.kb.get_document import router as get_document_router
from routes.kb.list_documents import router as list_documents_router
from routes.kb.list_synced_containers import router as list_synced_containers_router
from routes.kb.platform import router as platform_router
from routes.kb.preview_integration_source import router as preview_integration_source_router
from routes.kb.reprocess_document import router as reprocess_document_router
from routes.kb.search import router as search_router
from routes.kb.search_integration_sources import router as search_integration_sources_router
from routes.kb.stop_synced_container import router as stop_synced_container_router
from routes.kb.sync_synced_container import router as sync_synced_container_router
from routes.kb.update_document import router as update_document_router

router = APIRouter(prefix="/kb", tags=["kb"])
router.include_router(platform_router)
router.include_router(search_router)
router.include_router(list_documents_router)
router.include_router(get_document_router)
router.include_router(create_document_router)
router.include_router(create_document_from_url_router)
router.include_router(create_document_from_file_router)
router.include_router(create_document_from_integration_router)
router.include_router(create_documents_from_integration_container_router)
router.include_router(search_integration_sources_router)
router.include_router(browse_integration_sources_router)
router.include_router(preview_integration_source_router)
router.include_router(update_document_router)
router.include_router(delete_document_router)
router.include_router(reprocess_document_router)
router.include_router(list_synced_containers_router)
router.include_router(stop_synced_container_router)
router.include_router(sync_synced_container_router)

__all__ = ["router"]
