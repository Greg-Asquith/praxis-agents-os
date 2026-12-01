# apps/api/routes/kb/create_documents_from_integration_container.py

"""Import every source in an integration container as workspace knowledge documents."""

from fastapi import APIRouter, Depends, Request, status

from core.dependencies import (
    AsyncDbSessionDep,
    CurrentUserDep,
    CurrentWorkspaceDep,
    require_editor,
)
from services.kb.integration_sources import queue_integration_container_import
from services.kb.schemas import (
    KBIntegrationContainerImportQueued,
    KBIntegrationContainerImportRequest,
)

router = APIRouter(dependencies=[Depends(require_editor)])


@router.post("/documents/from-integration-container", status_code=status.HTTP_202_ACCEPTED)
async def create_documents_from_integration_container(
    request: Request,
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
    payload: KBIntegrationContainerImportRequest,
) -> KBIntegrationContainerImportQueued:
    workspace, membership = workspace_context
    return await queue_integration_container_import(
        db,
        request=request,
        actor=actor,
        workspace=workspace,
        membership=membership,
        payload=payload,
    )
