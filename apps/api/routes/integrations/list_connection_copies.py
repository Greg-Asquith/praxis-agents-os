# apps/api/routes/integrations/list_connection_copies.py

"""List the other workspaces that hold a copy of a connection's pasted key."""

from uuid import UUID

from fastapi import APIRouter, Depends

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep, require_owner
from services.integrations.connections import (
    list_connection_copies as list_connection_copies_service,
)
from services.integrations.connections.schemas import ConnectionCopyRead

router = APIRouter(dependencies=[Depends(require_owner)])


@router.get("/connections/{connection_id}/copies")
async def list_connection_copies(
    connection_id: UUID,
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> list[ConnectionCopyRead]:
    workspace, membership = workspace_context
    return await list_connection_copies_service(
        db,
        connection_id=connection_id,
        actor=actor,
        workspace=workspace,
        membership=membership,
    )
