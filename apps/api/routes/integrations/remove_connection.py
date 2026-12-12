# apps/api/routes/integrations/remove_connection.py

"""Removes a disconnected account from the list."""

from uuid import UUID

from fastapi import APIRouter, Depends

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep, require_editor
from services.integrations.connections import remove_connection as remove_connection_service

router = APIRouter(dependencies=[Depends(require_editor)])


@router.delete("/connections/{connection_id}", status_code=204)
async def remove_connection(
    connection_id: UUID,
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> None:
    workspace, membership = workspace_context
    await remove_connection_service(
        db,
        connection_id=connection_id,
        actor=actor,
        workspace=workspace,
        membership=membership,
    )
