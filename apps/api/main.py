# apps/api/main.py

"""
Main application entry point.

Initializes the FastAPI application with all routes and middleware.
"""

import asyncio
import logging
import secrets
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST

from core.database import (
    check_database_connection,
    close_db_connections,
    get_maintenance_async_db_session_factory,
)
from core.exceptions.auth import AuthenticationError
from core.exceptions.exception_handlers import register_exception_handlers
from core.exceptions.general import NotFoundError
from core.logging import setup_logging
from core.notifications import NotificationListener
from core.observability import get_metrics, setup_agent_tracing
from core.settings import settings
from middleware import (
    ArtifactHostMiddleware,
    AuditContextMiddleware,
    BodySizeLimitMiddleware,
    CSRFMiddleware,
    DBSessionMiddleware,
    RateLimitMiddleware,
    RequestIDMiddleware,
    RequestLoggingMiddleware,
    SecurityHeadersMiddleware,
)
from routes import api_router, artifact_serving_router, health_router
from services.agents.models import close_vertex_clients
from services.agents.runtime import run_task_registry, sweep_abandoned_agent_runs_on_startup
from services.agents.runtime.code_mode.executor import close_code_mode_executor
from services.agents.runtime.events import STREAM_VERSION_HEADER
from services.agents.runtime.run_notifications import CANCEL_CHANNEL, stop_cancelled_local_run
from services.datasets.worker import close_dataset_worker_pool
from services.documents.worker import close_document_worker_pool
from services.jobs.domain import JOB_READY_CHANNEL
from services.notifications.registration import register_notification_action_handlers
from services.runtime_catalogs import assemble_runtime_catalogs
from services.security import ensure_application_encryption_keys_loaded
from workers.prompt_jobs import PromptJobLane

# Initialize logging as early as possible so all subsequent loggers/middleware use it
setup_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for startup and shutdown events"""
    # Startup
    logger.info("Starting FastAPI application...")
    if settings.ARTIFACT_ALLOW_APP_DOMAIN and settings.ENVIRONMENT != "local":
        logger.warning(
            "Artifact previews and share links are served without separate-site "
            "isolation because ARTIFACT_ALLOW_APP_DOMAIN is true"
        )
    assemble_runtime_catalogs()
    setup_agent_tracing()
    register_notification_action_handlers()
    logger.info("Notification action handlers registered")

    # Verify database connection
    try:
        await check_database_connection()
        logger.info("Database connection verified and healthy")
    except Exception:
        logger.error("Database connection failed", exc_info=True)
        raise

    session_factory = get_maintenance_async_db_session_factory()
    async with session_factory() as db:
        await ensure_application_encryption_keys_loaded(db)
    logger.info("Application encryption key ring loaded")

    await sweep_abandoned_agent_runs_on_startup()
    prompt_jobs = PromptJobLane()
    notifications = NotificationListener(
        {
            CANCEL_CHANNEL: stop_cancelled_local_run,
            JOB_READY_CHANNEL: prompt_jobs.on_job_ready,
        }
    )
    notifications.start()
    prompt_jobs.start()

    yield

    # Shutdown
    logger.info("Shutting down FastAPI application...")
    try:
        await asyncio.gather(
            run_task_registry.drain(max_wait_seconds=settings.AGENT_RUN_SHUTDOWN_DRAIN_SECONDS),
            prompt_jobs.stop(),
        )
    finally:
        try:
            await notifications.stop()
            await close_code_mode_executor()
        finally:
            try:
                await close_document_worker_pool()
            finally:
                try:
                    await close_dataset_worker_pool()
                finally:
                    try:
                        await close_vertex_clients()
                    finally:
                        await close_db_connections()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
    # Request traces would export sign-in codes and signed links from URLs.
    telemetry={"tracing": False, "metrics": False, "logs": False},
)

# Register middleware. Starlette uses LIFO order: the LAST call to
# add_middleware produces the OUTERMOST layer (first to run on the request
# path). The intended request-entry order is:
#   CORS → RequestID → SecurityHeaders → ArtifactHost → CSRF → BodySizeLimit
#   → RequestLogging → DBSession → RateLimit → AuditContext → route
# RequestID is outermost (below CORS) so error responses short-circuited by
# CSRF (403) or BodySizeLimit (413) still carry X-Request-ID for correlation.
# ArtifactHost sits above CSRF so host-mismatched requests are refused before
# any cookie/CSRF handling while still passing back through SecurityHeaders.
app.add_middleware(AuditContextMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(DBSessionMiddleware)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(BodySizeLimitMiddleware)
app.add_middleware(CSRFMiddleware)
app.add_middleware(ArtifactHostMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestIDMiddleware)

# Register CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
    allow_headers=[
        "Content-Type",
        "Authorization",
        "X-Workspace",
        "X-CSRF-Token",
        "X-Praxis-App-Frame-Token",
        "X-Request-ID",
        "Accept",
        "Origin",
        "User-Agent",
    ],
    expose_headers=[STREAM_VERSION_HEADER],
)

# Register custom exception handlers including overrides for FastAPI and Starlette built-in HTTPException
register_exception_handlers(app)

# Register API routes.
app.include_router(api_router)
# Cookie-free, signed artifact serving surface.
app.include_router(artifact_serving_router)
# Root operational probes stay outside the versioned product API.
app.include_router(health_router)


@app.get("/api/metrics", include_in_schema=False)
async def metrics(request: Request) -> Response:
    if not settings.METRICS_ENABLED:
        raise NotFoundError("Not found")

    if settings.METRICS_TOKEN:
        auth = request.headers.get("Authorization", "")
        if not secrets.compare_digest(auth, f"Bearer {settings.METRICS_TOKEN}"):
            raise AuthenticationError("Invalid metrics credentials")

    return Response(content=get_metrics(), media_type=CONTENT_TYPE_LATEST)


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG,
        log_level="info",
        access_log=False,
    )
