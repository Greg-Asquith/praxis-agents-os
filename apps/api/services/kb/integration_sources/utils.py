# apps/api/services/kb/integration_sources/utils.py

"""Shared integration-source lookup helpers."""

import json
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import NotFoundError
from core.exceptions.integration import IntegrationAuthError
from core.settings import settings
from models.integrations import IntegrationConnection, IntegrationResource
from models.jobs import Job
from models.kb import KBSyncedContainer
from services.integrations.domain import CONNECTION_STATUSES_WITHOUT_USABLE_CREDENTIALS
from services.integrations.plugin import (
    PROVIDER_PLUGINS,
    BrowseKnowledgeSourcesFn,
    KnowledgeSourceDisconnectedError,
)
from services.kb.integration_sources.domain import (
    CONTAINER_IMPORT_NOTIFICATION_TYPE,
    CONTAINER_SYNC_PAUSED_NOTIFICATION_TYPE,
    KB_IMPORT_CONTAINER_JOB_KIND,
    SYNCED_CONTAINER_CHECK_HASH,
    SYNCED_CONTAINER_SUBJECT_TYPE,
    AuthorizedIntegrationKnowledgeSource,
    ContainerImportOutcome,
    ContainerImportStopReason,
)
from services.kb.schemas import KBIntegrationContainerImportJob
from services.notifications import create_notification

UnavailableErrorFactory = Callable[[str | None], Exception]

_STOP_REASON_SENTENCES = {
    "access_lost": (
        "The import stopped because the folder is no longer accessible through your"
        " connected account."
    ),
    "disconnected": (
        "The import stopped because your connection needs attention. Reconnect it, then"
        " import the folder again."
    ),
    "write_access": (
        "The import stopped because you can no longer add documents in this workspace."
    ),
    "failed": (
        "The import stopped before it finished. Import the folder again to continue where"
        " it stopped."
    ),
}

_SYNC_PAUSE_SENTENCES = {
    "access_lost": "The folder is no longer accessible through your connected account.",
    "disconnected": (
        "Your connection needs attention. Reconnect it, and new files are added again at"
        " the next check."
    ),
    "write_access": "You can no longer add documents in this workspace.",
    "failed": "The last check didn't finish. The next check tries again.",
}


def map_knowledge_source_auth_error(
    exc: IntegrationAuthError,
) -> KnowledgeSourceDisconnectedError:
    """Maps provider grant loss without representing it as Praxis session loss."""
    return KnowledgeSourceDisconnectedError(
        "The integration connection must be reauthorized",
        provider_key=exc.provider_key,
        connection_id=exc.connection_id,
        operation=exc.operation,
        original_error=exc,
        failure_disposition=exc.failure_disposition,
    )


async def load_personal_knowledge_source(
    db: AsyncSession,
    *,
    resource_id: UUID,
    owner_user_id: UUID,
    unavailable_error: UnavailableErrorFactory,
) -> AuthorizedIntegrationKnowledgeSource:
    """Load one usable personal resource and its provider source contribution."""
    row = (
        await db.execute(
            select(IntegrationResource, IntegrationConnection)
            .join(
                IntegrationConnection,
                IntegrationConnection.id == IntegrationResource.connection_id,
            )
            .where(
                IntegrationResource.id == resource_id,
                IntegrationResource.deleted.is_(False),
                IntegrationResource.availability == "available",
                IntegrationConnection.deleted.is_(False),
                IntegrationConnection.owner_user_id == owner_user_id,
                IntegrationConnection.owner_workspace_id.is_(None),
                IntegrationConnection.status.not_in(CONNECTION_STATUSES_WITHOUT_USABLE_CREDENTIALS),
            )
            .execution_options(populate_existing=True)
        )
    ).one_or_none()
    if row is None:
        raise unavailable_error(None)

    resource, connection = row
    plugin = PROVIDER_PLUGINS.get(connection.provider_key)
    definition = plugin.knowledge_source if plugin is not None else None
    if definition is None or resource.resource_type not in definition.resource_types:
        raise unavailable_error(connection.provider_key)
    return AuthorizedIntegrationKnowledgeSource(
        connection=connection,
        resource=resource,
        definition=definition,
    )


def require_browsable_source(
    authorized: AuthorizedIntegrationKnowledgeSource,
) -> BrowseKnowledgeSourcesFn:
    """Returns the provider's browse operation, hiding providers that contribute none."""
    browse = authorized.definition.browse
    if browse is None:
        raise NotFoundError(
            "This source can't be browsed",
            resource_type="integration_resource",
            resource_id=str(authorized.resource.id),
        )
    return browse


def container_reference_key(container: dict[str, Any]) -> str:
    """Returns the stable key that identifies one container reference."""
    return sha256(json.dumps(container, sort_keys=True).encode()).hexdigest()


async def queue_synced_container_check(
    db: AsyncSession, container: KBSyncedContainer, *, priority: int = 100
) -> Job:
    """Queues one check of a synced container, or returns the check already waiting."""
    from services.jobs.enqueue_job import enqueue_job

    return await enqueue_job(
        db,
        kind=KB_IMPORT_CONTAINER_JOB_KIND,
        workspace_id=container.workspace_id,
        subject_type=SYNCED_CONTAINER_SUBJECT_TYPE,
        subject_id=container.id,
        payload=KBIntegrationContainerImportJob(
            integration_resource_id=container.integration_resource_id,
            container=container.container,
            title=container.title,
            recursive=container.recursive,
            is_private=container.is_private,
            synced_container_id=container.id,
        ).model_dump(mode="json"),
        content_hash=SYNCED_CONTAINER_CHECK_HASH,
        priority=priority,
        initiated_by_user_id=container.created_by_user_id,
    )


async def record_synced_container_check(
    db: AsyncSession,
    synced_container_id: UUID | None,
    *,
    status: str,
) -> tuple[KBSyncedContainer | None, str | None]:
    """Stamps one finished check on a live synced container.

    Returns the container with the status it had before, or two empty values when the
    job has no synced container or the person stopped syncing it.
    """
    if synced_container_id is None:
        return None, None
    container = await db.scalar(
        select(KBSyncedContainer)
        .where(
            KBSyncedContainer.id == synced_container_id,
            KBSyncedContainer.deleted.is_(False),
        )
        .execution_options(populate_existing=True)
    )
    if container is None:
        return None, None
    previous_status = container.last_status
    container.last_status = status
    container.last_checked_at = datetime.now(UTC)
    await db.flush()
    return container, previous_status


async def notify_container_import_outcome(
    db: AsyncSession,
    *,
    job: Job,
    outcome: ContainerImportOutcome,
    synced: bool = False,
) -> None:
    """Tells the person who started a container import what it did."""
    if job.initiated_by_user_id is None:
        return
    title = (job.payload or {}).get("title")
    source = f' from "{title}"' if isinstance(title, str) and title else ""
    sentences = [
        f"Added {_count(outcome.imported, 'document')}{source}."
        if outcome.imported
        else f"No new documents were added{source}."
    ]
    if outcome.already_imported:
        sentences.append(
            f"{_count(outcome.already_imported, 'file')} already in the Knowledge Base"
            " didn't need importing."
        )
    if outcome.removed:
        sentences.append(
            f"{_count(outcome.removed, 'file')} you deleted from the Knowledge Base stayed"
            " out. To bring one back, import it on its own."
        )
    if outcome.not_supported:
        sentences.append(
            f"{_count(outcome.not_supported, 'item')} couldn't be imported because the type"
            " or size isn't supported."
        )
    follows_up = synced and outcome.stop_reason is None
    if outcome.over_limit and follows_up:
        sentences.append(
            f"{_count(outcome.over_limit, 'more file')} will be added over the next few minutes."
        )
    elif outcome.over_limit:
        sentences.append(
            f"{_count(outcome.over_limit, 'more file')} didn't fit: one import adds up to"
            f" {settings.KB_FOLDER_IMPORT_MAX_FILES:,} documents. Import the folder again to"
            " add them."
        )
    if outcome.incomplete:
        sentences.append("Some subfolders weren't reached. Import them separately.")
    if outcome.stop_reason is not None:
        sentences.append(_STOP_REASON_SENTENCES[outcome.stop_reason])
    elif synced:
        sentences.append("New files added to this folder are imported automatically.")
    await create_notification(
        db,
        notification_type=CONTAINER_IMPORT_NOTIFICATION_TYPE,
        title="Folder import stopped" if outcome.stop_reason else "Folder import finished",
        body=" ".join(sentences),
        payload={"job_id": str(job.id), **asdict(outcome)},
        recipient_user_id=str(job.initiated_by_user_id),
        workspace_id=str(job.workspace_id) if job.workspace_id else None,
        source="knowledge_base",
    )


async def notify_container_sync_paused(
    db: AsyncSession,
    *,
    job: Job,
    reason: ContainerImportStopReason,
) -> None:
    """Tells the person whose synced container stopped adding new sources why."""
    if job.initiated_by_user_id is None:
        return
    title = (job.payload or {}).get("title")
    folder = f'"{title}"' if isinstance(title, str) and title else "a synced folder"
    await create_notification(
        db,
        notification_type=CONTAINER_SYNC_PAUSED_NOTIFICATION_TYPE,
        title="Folder sync paused",
        body=f"New files from {folder} aren't being added. {_SYNC_PAUSE_SENTENCES[reason]}",
        payload={"job_id": str(job.id), "stop_reason": reason},
        recipient_user_id=str(job.initiated_by_user_id),
        workspace_id=str(job.workspace_id) if job.workspace_id else None,
        source="knowledge_base",
    )


def _count(number: int, noun: str) -> str:
    return f"{number:,} {noun}{'' if number == 1 else 's'}"
