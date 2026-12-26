# apps/api/routes/home/set_default_widgets.py

"""Save the caller's Home widgets as the workspace default."""

from fastapi import APIRouter, Depends, Request

from core.dependencies import (
    AsyncDbSessionDep,
    CurrentUserDep,
    CurrentWorkspaceDep,
    require_owner,
)
from services.home import set_default_home_widgets
from services.home.schemas import HomeWidgetsRead

router = APIRouter(dependencies=[Depends(require_owner)])


@router.put("/widgets/default")
async def set_default_widgets(
    request: Request,
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> HomeWidgetsRead:
    workspace, _membership = workspace_context
    return await set_default_home_widgets(db, request=request, actor=actor, workspace=workspace)
