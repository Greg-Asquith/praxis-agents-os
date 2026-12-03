# apps/api/routes/kb/list_synced_containers.py

"""List the containers the caller keeps in sync with the Knowledge Base."""

from fastapi import APIRouter, Depends

from core.dependencies import (
    AsyncDbSessionDep,
    CurrentUserDep,
    CurrentWorkspaceDep,
    require_read,
)
from services.kb.schemas import KBSyncedContainersResponse
from services.kb.synced_containers import list_synced_containers as list_synced_containers_service

router = APIRouter(dependencies=[Depends(require_read)])


@router.get("/synced-containers")
async def list_synced_containers(
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> KBSyncedContainersResponse:
    workspace, _membership = workspace_context
    return await list_synced_containers_service(db, actor=actor, workspace=workspace)
