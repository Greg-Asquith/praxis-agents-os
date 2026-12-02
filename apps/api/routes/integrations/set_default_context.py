# apps/api/routes/integrations/set_default_context.py

"""Save or clear the workspace's default active context."""

from fastapi import APIRouter, Depends, Request

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep, require_owner
from services.integrations.context import (
    get_default_context,
    set_default_context as set_default_context_service,
)
from services.integrations.context.schemas import DefaultContextRead, DefaultContextTargets

router = APIRouter(dependencies=[Depends(require_owner)])


@router.put("/context/default")
async def set_default_context(
    payload: DefaultContextTargets,
    request: Request,
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> DefaultContextRead:
    workspace, _membership = workspace_context
    workspace = await set_default_context_service(
        db,
        request=request,
        actor=actor,
        workspace_id=workspace.id,
        targets=payload,
    )
    return await get_default_context(db, actor=actor, workspace=workspace)
