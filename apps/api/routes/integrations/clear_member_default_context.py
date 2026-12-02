# apps/api/routes/integrations/clear_member_default_context.py

"""Clear the caller's own default active context, returning them to the workspace default."""

from fastapi import APIRouter, Depends, Request

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep, require_read
from services.integrations.context import get_default_context, set_member_default_context
from services.integrations.context.schemas import DefaultContextRead

router = APIRouter(dependencies=[Depends(require_read)])


@router.delete("/context/default/mine")
async def clear_member_default(
    request: Request,
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> DefaultContextRead:
    workspace, _membership = workspace_context
    workspace = await set_member_default_context(
        db,
        request=request,
        actor=actor,
        workspace_id=workspace.id,
        targets=None,
    )
    return await get_default_context(db, actor=actor, workspace=workspace)
