# apps/api/routes/home/reset_widgets.py

"""Clear the caller's own Home layout."""

from fastapi import APIRouter

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep
from services.home import reset_home_widgets
from services.home.schemas import HomeWidgetsRead

router = APIRouter()


@router.delete("/widgets/mine")
async def reset_widgets(
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> HomeWidgetsRead:
    workspace, _membership = workspace_context
    return await reset_home_widgets(db, actor=actor, workspace=workspace)
