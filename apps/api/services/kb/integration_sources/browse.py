# apps/api/services/kb/integration_sources/browse.py

"""Browse one authorized integration resource for Knowledge Base sources."""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import NotFoundError
from core.exceptions.integration import IntegrationAuthError
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.integrations.plugin import KnowledgeSourceSearchPage
from services.kb.documents.utils import require_kb_write_access
from services.kb.integration_sources.authorize import authorize_integration_knowledge_source
from services.kb.integration_sources.utils import map_knowledge_source_auth_error


async def browse_integration_knowledge_sources(
    db: AsyncSession,
    *,
    integration_resource_id: UUID,
    actor: User,
    workspace: Workspace,
    membership: WorkspaceMembership,
    parent: dict[str, Any] | None,
    cursor: str | None,
    limit: int,
) -> KnowledgeSourceSearchPage:
    """Returns one page of a container's children from one actor-owned integration resource."""
    require_kb_write_access(membership)
    authorized = await authorize_integration_knowledge_source(
        db,
        integration_resource_id=integration_resource_id,
        actor=actor,
        workspace=workspace,
    )
    browse = authorized.definition.browse
    if browse is None:
        raise NotFoundError(
            "This source can't be browsed",
            resource_type="integration_resource",
            resource_id=str(integration_resource_id),
        )
    await db.commit()
    try:
        return await browse(
            db,
            authorized.connection,
            authorized.resource,
            parent,
            cursor,
            limit,
        )
    except IntegrationAuthError as exc:
        raise map_knowledge_source_auth_error(exc) from exc
