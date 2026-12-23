# apps/api/routes/__init__.py

"""API route registry."""

from fastapi import APIRouter

from core.settings import settings
from custom.routes import router as custom_router
from routes.agent_runs import router as agent_runs_router
from routes.agents import router as agents_router
from routes.artifact_serving import router as artifact_serving_router
from routes.artifacts import router as artifacts_router
from routes.audit_events import router as audit_events_router
from routes.auth import router as auth_router
from routes.brand_kits import router as brand_kits_router
from routes.classifiers import router as classifiers_router
from routes.conversations import router as conversations_router
from routes.email_suppressions import router as email_suppressions_router
from routes.files import router as files_router
from routes.health import router as health_router
from routes.home import router as home_router
from routes.integrations import router as integrations_router
from routes.kb import router as kb_router
from routes.mail_merges import router as mail_merges_router
from routes.memories import router as memories_router
from routes.meta import router as meta_router
from routes.models import router as models_router
from routes.notifications import router as notifications_router
from routes.platform_usage import router as platform_usage_router
from routes.schedules import router as schedules_router
from routes.security_events import router as security_events_router
from routes.skills import router as skills_router
from routes.status import router as status_router
from routes.storage import router as storage_router
from routes.tools import router as tools_router
from routes.usage import router as usage_router
from routes.users import router as users_router
from routes.web import router as web_router
from routes.workspaces import router as workspaces_router

api_router = APIRouter(prefix=settings.API_V1_PREFIX)
api_router.include_router(agent_runs_router)
api_router.include_router(artifacts_router)
api_router.include_router(agents_router)
api_router.include_router(audit_events_router)
api_router.include_router(auth_router)
api_router.include_router(brand_kits_router)
api_router.include_router(classifiers_router)
api_router.include_router(conversations_router)
api_router.include_router(email_suppressions_router)
api_router.include_router(files_router)
api_router.include_router(home_router)
api_router.include_router(integrations_router)
api_router.include_router(kb_router)
api_router.include_router(mail_merges_router)
api_router.include_router(memories_router)
api_router.include_router(meta_router)
api_router.include_router(models_router)
api_router.include_router(notifications_router)
api_router.include_router(platform_usage_router)
api_router.include_router(schedules_router)
api_router.include_router(security_events_router)
api_router.include_router(skills_router)
api_router.include_router(status_router)
api_router.include_router(storage_router)
api_router.include_router(tools_router)
api_router.include_router(usage_router)
api_router.include_router(users_router)
api_router.include_router(web_router)
api_router.include_router(workspaces_router)
# Deployment routes share one prefix so they can't shadow a core route.
api_router.include_router(custom_router, prefix="/custom")

__all__ = ["api_router", "artifact_serving_router", "health_router"]
