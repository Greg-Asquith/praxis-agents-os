# apps/api/services/kb/integration_sources/import_container.py

"""Import every source in one integration container into the Knowledge Base."""

import json
from collections import deque
from hashlib import sha256
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_async_db_session_factory, set_session_tenant_context
from core.exceptions.auth import AuthorizationError
from core.exceptions.general import AppValidationError, NotFoundError
from core.exceptions.integration import (
    IntegrationAuthError,
    IntegrationNotFoundError,
    IntegrationPermissionError,
)
from core.settings import settings
from models.jobs import Job
from models.kb import KBDocument
from models.user import User
from models.workspace import Workspace
from services.audit_events import AuditAction
from services.integrations.plugin import (
    KnowledgeSourceAccessLostError,
    KnowledgeSourceDisconnectedError,
    KnowledgeSourceSearchPage,
)
from services.kb.create_document import create_kb_document
from services.kb.documents.utils import record_document_audit, user_provenance
from services.kb.domain import KB_SOURCE_INTEGRATION
from services.kb.integration_sources.domain import (
    AuthorizedIntegrationKnowledgeSource,
    ContainerImportOutcome,
)
from services.kb.integration_sources.reauthorize import (
    reauthorize_integration_knowledge_source,
)
from services.kb.integration_sources.utils import (
    notify_container_import_outcome,
    require_browsable_source,
)
from services.kb.schemas import KBIntegrationContainerImportJob
from services.kb.utils import require_kb_workspace_id

BROWSE_PAGE_SIZE = 200
# Bounds the walk when a tree is deep, mostly empty, or loops through a shortcut.
MAX_DEPTH = 5
MAX_BROWSE_PAGES = 100


async def import_integration_container(db: AsyncSession, job: Job) -> None:
    """Creates one document per importable source in the container, then notifies the actor.

    The walk reads the provider through the actor's personal grant on its own session and
    commits each page, so a stopped walk keeps the documents it created.
    """
    payload = KBIntegrationContainerImportJob.model_validate(job.payload)
    workspace_id = require_kb_workspace_id(job.workspace_id)
    if job.initiated_by_user_id is None:
        raise AppValidationError("Container imports require an initiating user")
    outcome = ContainerImportOutcome()
    session_factory = get_async_db_session_factory()
    async with session_factory() as walk_db:
        await set_session_tenant_context(
            walk_db, workspace_id=workspace_id, user_id=job.initiated_by_user_id
        )
        try:
            await _walk(
                walk_db,
                workspace_id=workspace_id,
                actor_id=job.initiated_by_user_id,
                payload=payload,
                outcome=outcome,
            )
        except AuthorizationError:
            outcome.stop_reason = "write_access"
        except (
            KnowledgeSourceAccessLostError,
            IntegrationPermissionError,
            IntegrationNotFoundError,
        ):
            outcome.stop_reason = "access_lost"
        except (NotFoundError, IntegrationAuthError, KnowledgeSourceDisconnectedError):
            outcome.stop_reason = "disconnected"
    await notify_container_import_outcome(db, job=job, outcome=outcome)


async def _walk(
    db: AsyncSession,
    *,
    workspace_id: UUID,
    actor_id: UUID,
    payload: KBIntegrationContainerImportJob,
    outcome: ContainerImportOutcome,
) -> None:
    actor = await db.get(User, actor_id)
    workspace = await db.get(Workspace, workspace_id)
    if actor is None or workspace is None:
        raise NotFoundError("Integration resource not found", resource_type="integration_resource")

    async def authorize() -> AuthorizedIntegrationKnowledgeSource:
        return await reauthorize_integration_knowledge_source(
            db,
            integration_resource_id=payload.integration_resource_id,
            membership_id=payload.membership_id,
            actor=actor,
            workspace=workspace,
        )

    authorized = await authorize()
    containers = deque([(payload.container, 1)])
    entered: set[str] = set()
    pages_read = 0
    while containers:
        container, depth = containers.popleft()
        key = json.dumps(container, sort_keys=True)
        if key in entered:
            continue
        entered.add(key)
        cursor: str | None = None
        while True:
            if pages_read == MAX_BROWSE_PAGES:
                outcome.incomplete = True
                return
            pages_read += 1
            browse = require_browsable_source(authorized)
            # Credential refresh and provider reads must not inherit the authorization transaction.
            await db.commit()
            page = await browse(
                db, authorized.connection, authorized.resource, container, cursor, BROWSE_PAGE_SIZE
            )
            authorized = await authorize()
            await _import_page(
                db,
                authorized=authorized,
                workspace_id=workspace_id,
                actor=actor,
                page=page,
                is_private=payload.is_private,
                outcome=outcome,
            )
            if payload.recursive:
                children = [item.reference for item in page.items if item.browsable]
                if depth < MAX_DEPTH:
                    containers.extend((child, depth + 1) for child in children)
                elif children:
                    outcome.incomplete = True
            cursor = page.next_cursor
            if cursor is None:
                break


async def _import_page(
    db: AsyncSession,
    *,
    authorized: AuthorizedIntegrationKnowledgeSource,
    workspace_id: UUID,
    actor: User,
    page: KnowledgeSourceSearchPage,
    is_private: bool,
    outcome: ContainerImportOutcome,
) -> None:
    """Creates the page's missing documents in one short transaction and commits it."""
    resource = authorized.resource
    provider_key = authorized.connection.provider_key
    outcome.not_supported += page.hidden_count
    sources = [item for item in page.items if item.importable]
    # Two walks of one resource take turns, so neither misses the other's documents.
    lock_material = f"kb-container-import:{resource.id}".encode()
    lock_key = int.from_bytes(sha256(lock_material).digest()[:8], "big", signed=True)
    await db.execute(select(func.pg_advisory_xact_lock(lock_key)))
    known = set(
        await db.scalars(
            select(KBDocument.external_id).where(
                KBDocument.workspace_id == workspace_id,
                KBDocument.integration_resource_id == resource.id,
                KBDocument.external_id.in_([source.external_id for source in sources]),
                KBDocument.source_type == KB_SOURCE_INTEGRATION,
                KBDocument.deleted.is_(False),
            )
        )
    )
    for source in sources:
        if source.external_id in known:
            outcome.already_imported += 1
            continue
        if outcome.imported >= settings.KB_FOLDER_IMPORT_MAX_FILES:
            outcome.over_limit += 1
            continue
        known.add(source.external_id)
        try:
            async with db.begin_nested():
                document = await create_kb_document(
                    db,
                    workspace_id=workspace_id,
                    source_type=KB_SOURCE_INTEGRATION,
                    title=source.title,
                    created_by_user_id=actor.id,
                    url=source.url,
                    external_id=source.external_id,
                    integration_resource_id=resource.id,
                    is_private=is_private,
                    provenance=user_provenance(
                        user_id=actor.id,
                        source_type=KB_SOURCE_INTEGRATION,
                        origin_ref=source.url,
                    ),
                    meta={"provider_key": provider_key, "source_title": source.title[:500]},
                )
        except AppValidationError:
            # One source the Knowledge Base rejects must not end the import of the rest.
            outcome.not_supported += 1
            continue
        await record_document_audit(
            db,
            request=None,
            actor=actor,
            document=document,
            action=AuditAction.CREATE,
            details={
                "source_type": document.source_type,
                "is_private": document.is_private,
                "provider_key": provider_key,
                "container_import": True,
            },
        )
        outcome.imported += 1
    await db.commit()
