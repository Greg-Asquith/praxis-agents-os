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
from models.kb import KBDocument, KBIntegrationSourceExclusion, KBSyncedContainer
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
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
    SYNCED_CONTAINER_READY,
    AuthorizedIntegrationKnowledgeSource,
    ContainerImportOutcome,
)
from services.kb.integration_sources.reauthorize import (
    reauthorize_integration_knowledge_source,
)
from services.kb.integration_sources.utils import (
    notify_container_import_outcome,
    notify_container_sync_paused,
    queue_synced_container_check,
    record_synced_container_check,
    require_browsable_source,
)
from services.kb.schemas import KBIntegrationContainerImportJob
from services.kb.utils import require_kb_workspace_id

BROWSE_PAGE_SIZE = 200
# Bounds the walk when a tree is deep, mostly empty, or loops through a shortcut.
MAX_DEPTH = 5
MAX_BROWSE_PAGES = 100
# Live synced containers one person can keep in one workspace.
MAX_SYNCED_CONTAINERS = 25


async def import_integration_container(db: AsyncSession, job: Job) -> None:
    """Creates one document per importable source in the container, then reports the result.

    The walk reads the provider through the actor's personal grant on its own session and
    commits each page, so a stopped walk keeps the documents it created. An import a person
    started ends with a notification. A check of a synced container notifies only when it
    first stops working, and queues the next check while sources remain over the limit.
    """
    payload = KBIntegrationContainerImportJob.model_validate(job.payload)
    workspace_id = require_kb_workspace_id(job.workspace_id)
    if job.initiated_by_user_id is None:
        raise AppValidationError("Container imports require an initiating user")
    is_check = payload.membership_id is None
    outcome = ContainerImportOutcome()
    # Ends the job's read transaction, so its connection doesn't wait on the walk.
    await db.commit()
    session_factory = get_async_db_session_factory()
    async with session_factory() as walk_db:
        await set_session_tenant_context(
            walk_db, workspace_id=workspace_id, user_id=job.initiated_by_user_id
        )
        synced = await _live_synced_container(walk_db, payload.synced_container_id)
        if synced is None and is_check:
            return
        try:
            await _walk(
                walk_db,
                workspace_id=workspace_id,
                actor_id=job.initiated_by_user_id,
                payload=payload,
                synced=synced,
                outcome=outcome,
                priority=job.priority,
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
        synced, previous_status = await record_synced_container_check(
            walk_db,
            payload.synced_container_id,
            status=outcome.stop_reason or SYNCED_CONTAINER_READY,
        )
        await walk_db.commit()
    if not is_check:
        await notify_container_import_outcome(
            db, job=job, outcome=outcome, synced=synced is not None
        )
    elif outcome.stop_reason is not None and previous_status == SYNCED_CONTAINER_READY:
        await notify_container_sync_paused(db, job=job, reason=outcome.stop_reason)
    # A walk that created nothing queues no follow-up, so a zero limit can't loop.
    caught_up = outcome.over_limit == 0 or outcome.imported == 0
    if synced is not None and outcome.stop_reason is None and not caught_up:
        await queue_synced_container_check(db, synced, priority=job.priority)


async def _live_synced_container(
    db: AsyncSession, synced_container_id: UUID | None
) -> KBSyncedContainer | None:
    if synced_container_id is None:
        return None
    return await db.scalar(
        select(KBSyncedContainer).where(
            KBSyncedContainer.id == synced_container_id,
            KBSyncedContainer.deleted.is_(False),
        )
    )


async def _walk(
    db: AsyncSession,
    *,
    workspace_id: UUID,
    actor_id: UUID,
    payload: KBIntegrationContainerImportJob,
    synced: KBSyncedContainer | None,
    outcome: ContainerImportOutcome,
    priority: int,
) -> None:
    actor = await db.get(User, actor_id)
    workspace = await db.get(Workspace, workspace_id)
    if actor is None or workspace is None:
        raise NotFoundError("Integration resource not found", resource_type="integration_resource")
    # The synced row wins over the job, so a change to it applies to a check already queued.
    chosen = synced or payload
    root = chosen.container
    recursive = chosen.recursive
    is_private = chosen.is_private

    async def authorize() -> AuthorizedIntegrationKnowledgeSource:
        # A check has no requesting membership, so it uses the one the person holds today.
        membership_id = payload.membership_id or await db.scalar(
            select(WorkspaceMembership.id).where(
                WorkspaceMembership.workspace_id == workspace_id,
                WorkspaceMembership.user_id == actor_id,
                WorkspaceMembership.deleted.is_(False),
            )
        )
        if membership_id is None:
            raise AuthorizationError("Requires workspace write access")
        return await reauthorize_integration_knowledge_source(
            db,
            integration_resource_id=payload.integration_resource_id,
            membership_id=membership_id,
            actor=actor,
            workspace=workspace,
        )

    authorized = await authorize()
    containers = deque([(root, 1)])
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
                is_private=is_private,
                keep_deleted_out=synced is not None,
                outcome=outcome,
                priority=priority,
            )
            if recursive:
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
    keep_deleted_out: bool,
    outcome: ContainerImportOutcome,
    priority: int,
) -> None:
    """Creates the page's missing documents in one short transaction and commits it.

    For a synced container, a source whose document was deleted stays out.
    """
    resource = authorized.resource
    provider_key = authorized.connection.provider_key
    outcome.not_supported += page.hidden_count
    sources = [item for item in page.items if item.importable]
    # Two walks of one resource take turns, so neither misses the other's documents.
    lock_material = f"kb-container-import:{resource.id}".encode()
    lock_key = int.from_bytes(sha256(lock_material).digest()[:8], "big", signed=True)
    await db.execute(select(func.pg_advisory_xact_lock(lock_key)))
    external_ids = [source.external_id for source in sources]
    documents = select(KBDocument.external_id, KBDocument.deleted).where(
        KBDocument.workspace_id == workspace_id,
        KBDocument.integration_resource_id == resource.id,
        KBDocument.external_id.in_(external_ids),
        KBDocument.source_type == KB_SOURCE_INTEGRATION,
    )
    if not keep_deleted_out:
        documents = documents.where(KBDocument.deleted.is_(False))
    rows = (await db.execute(documents)).all()
    known = {external_id for external_id, deleted in rows if not deleted}
    removed = {external_id for external_id, deleted in rows if deleted}
    if keep_deleted_out:
        removed.update(
            await db.scalars(
                select(KBIntegrationSourceExclusion.external_id).where(
                    KBIntegrationSourceExclusion.workspace_id == workspace_id,
                    KBIntegrationSourceExclusion.integration_resource_id == resource.id,
                    KBIntegrationSourceExclusion.external_id.in_(external_ids),
                )
            )
        )
    for source in sources:
        if source.external_id in known:
            outcome.already_imported += 1
            continue
        if source.external_id in removed:
            outcome.removed += 1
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
                    priority=priority,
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
