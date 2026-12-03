# apps/api/services/kb/synced_containers/list.py

"""List the containers a person keeps in sync with the Knowledge Base."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.integrations import IntegrationConnection, IntegrationResource
from models.kb import KBSyncedContainer
from models.user import User
from models.workspace import Workspace
from services.kb.schemas import KBSyncedContainerRead, KBSyncedContainersResponse


async def list_synced_containers(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
) -> KBSyncedContainersResponse:
    """Returns the actor's live synced containers in the workspace, by title."""
    rows = (
        await db.execute(
            select(
                KBSyncedContainer,
                IntegrationResource.display_name,
                IntegrationConnection.provider_key,
            )
            .outerjoin(
                IntegrationResource,
                IntegrationResource.id == KBSyncedContainer.integration_resource_id,
            )
            .outerjoin(
                IntegrationConnection,
                IntegrationConnection.id == IntegrationResource.connection_id,
            )
            .where(
                KBSyncedContainer.workspace_id == workspace.id,
                KBSyncedContainer.created_by_user_id == actor.id,
                KBSyncedContainer.deleted.is_(False),
            )
            .order_by(KBSyncedContainer.title, KBSyncedContainer.id)
        )
    ).all()
    return KBSyncedContainersResponse(
        items=[
            KBSyncedContainerRead(
                id=container.id,
                integration_resource_id=container.integration_resource_id,
                provider_key=provider_key,
                resource_name=resource_name,
                title=container.title,
                recursive=container.recursive,
                is_private=container.is_private,
                last_checked_at=container.last_checked_at,
                last_status=container.last_status,
                created_at=container.created_at,
            )
            for container, resource_name, provider_key in rows
        ]
    )
