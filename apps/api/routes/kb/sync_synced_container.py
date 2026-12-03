# apps/api/routes/kb/sync_synced_container.py

"""Check one synced container for new sources without waiting for the schedule."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Request, status

from core.dependencies import (
    AsyncDbSessionDep,
    CurrentUserDep,
    CurrentWorkspaceDep,
    require_editor,
)
from services.kb.schemas import KBIntegrationContainerImportQueued
from services.kb.synced_containers import queue_synced_container_check_now

router = APIRouter(dependencies=[Depends(require_editor)])


@router.post("/synced-containers/{synced_container_id}/sync", status_code=status.HTTP_202_ACCEPTED)
async def sync_synced_container(
    synced_container_id: Annotated[UUID, Path()],
    request: Request,
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> KBIntegrationContainerImportQueued:
    workspace, membership = workspace_context
    return await queue_synced_container_check_now(
        db,
        request=request,
        actor=actor,
        workspace=workspace,
        membership=membership,
        synced_container_id=synced_container_id,
    )
