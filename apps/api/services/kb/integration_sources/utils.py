# apps/api/services/kb/integration_sources/utils.py

"""Shared integration-source lookup helpers."""

from collections.abc import Callable
from dataclasses import asdict
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import NotFoundError
from core.exceptions.integration import IntegrationAuthError
from core.settings import settings
from models.integrations import IntegrationConnection, IntegrationResource
from models.jobs import Job
from services.integrations.domain import CONNECTION_STATUSES_WITHOUT_USABLE_CREDENTIALS
from services.integrations.plugin import (
    PROVIDER_PLUGINS,
    BrowseKnowledgeSourcesFn,
    KnowledgeSourceDisconnectedError,
)
from services.kb.integration_sources.domain import (
    CONTAINER_IMPORT_NOTIFICATION_TYPE,
    AuthorizedIntegrationKnowledgeSource,
    ContainerImportOutcome,
)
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


async def notify_container_import_outcome(
    db: AsyncSession,
    *,
    job: Job,
    outcome: ContainerImportOutcome,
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
    if outcome.not_supported:
        sentences.append(
            f"{_count(outcome.not_supported, 'item')} couldn't be imported because the type"
            " or size isn't supported."
        )
    if outcome.over_limit:
        sentences.append(
            f"{_count(outcome.over_limit, 'more file')} didn't fit: one import adds up to"
            f" {settings.KB_FOLDER_IMPORT_MAX_FILES:,} documents. Import the folder again to"
            " add them."
        )
    if outcome.incomplete:
        sentences.append("Some subfolders weren't reached. Import them separately.")
    if outcome.stop_reason is not None:
        sentences.append(_STOP_REASON_SENTENCES[outcome.stop_reason])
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


def _count(number: int, noun: str) -> str:
    return f"{number:,} {noun}{'' if number == 1 else 's'}"
