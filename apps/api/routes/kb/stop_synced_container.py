# apps/api/routes/kb/stop_synced_container.py

"""Stop keeping one container in sync with the Knowledge Base."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Request, Response, status

from core.dependencies import (
    AsyncDbSessionDep,
    CurrentUserDep,
    CurrentWorkspaceDep,
    require_read,
)
from services.kb.synced_containers import stop_synced_container as stop_synced_container_service

# Stopping removes no document, so a person who lost write access can still stop their own.
router = APIRouter(dependencies=[Depends(require_read)])


@router.delete("/synced-containers/{synced_container_id}", status_code=status.HTTP_204_NO_CONTENT)
async def stop_synced_container(
    synced_container_id: Annotated[UUID, Path()],
    request: Request,
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> Response:
    workspace, _membership = workspace_context
    await stop_synced_container_service(
        db,
        request=request,
        actor=actor,
        workspace=workspace,
        synced_container_id=synced_container_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
