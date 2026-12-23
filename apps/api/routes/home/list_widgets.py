# apps/api/routes/home/list_widgets.py

"""Read the caller's Home widgets."""

from fastapi import APIRouter

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep
from services.home import list_home_widgets
from services.home.schemas import HomeWidgetsRead

router = APIRouter()


@router.get("/widgets")
async def list_widgets(
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> HomeWidgetsRead:
    workspace, membership = workspace_context
    return await list_home_widgets(db, actor=actor, workspace=workspace, membership=membership)
