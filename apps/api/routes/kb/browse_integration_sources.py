# apps/api/routes/kb/browse_integration_sources.py

"""Browse an integration resource for Knowledge Base sources."""

from fastapi import APIRouter, Depends

from core.dependencies import (
    AsyncDbSessionDep,
    CurrentUserDep,
    CurrentWorkspaceDep,
    require_editor,
)
from services.integrations.plugin import KnowledgeSourceSearchPage
from services.kb.integration_sources import browse_integration_knowledge_sources
from services.kb.schemas import KBIntegrationSourceBrowseRequest

router = APIRouter(dependencies=[Depends(require_editor)])


@router.post("/integration-sources/browse")
async def browse_sources(
    body: KBIntegrationSourceBrowseRequest,
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> KnowledgeSourceSearchPage:
    workspace, membership = workspace_context
    return await browse_integration_knowledge_sources(
        db,
        integration_resource_id=body.integration_resource_id,
        actor=actor,
        workspace=workspace,
        membership=membership,
        parent=body.parent,
        cursor=body.cursor,
        limit=body.limit,
    )
