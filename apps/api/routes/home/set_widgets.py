# apps/api/routes/home/set_widgets.py

"""Replace the caller's Home widget layout."""

from fastapi import APIRouter

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep
from services.home import set_home_widgets
from services.home.schemas import HomeWidgetsRead, HomeWidgetsUpdateRequest

router = APIRouter()


@router.put("/widgets")
async def set_widgets(
    payload: HomeWidgetsUpdateRequest,
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> HomeWidgetsRead:
    workspace, _membership = workspace_context
    return await set_home_widgets(db, actor=actor, workspace=workspace, items=payload.items)
