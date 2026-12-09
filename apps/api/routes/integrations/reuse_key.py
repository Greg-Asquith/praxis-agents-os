# apps/api/routes/integrations/reuse_key.py

"""Connect with a pasted key from another workspace the actor manages."""

from fastapi import APIRouter, Depends

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep, require_owner
from services.integrations.connections import reuse_connection_key
from services.integrations.connections.schemas import ConnectionRead, ReuseKeyRequest

router = APIRouter(dependencies=[Depends(require_owner)])


@router.post("/connections/reuse-key")
async def reuse_key(
    payload: ReuseKeyRequest,
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> ConnectionRead:
    workspace, _membership = workspace_context
    return await reuse_connection_key(
        db,
        actor=actor,
        workspace=workspace,
        source_connection_id=payload.source_connection_id,
    )
