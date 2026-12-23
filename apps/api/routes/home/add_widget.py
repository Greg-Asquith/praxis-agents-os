# apps/api/routes/home/add_widget.py

"""Add one widget to the caller's Home."""

from fastapi import APIRouter

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep
from services.home import add_home_widget
from services.home.schemas import HomeWidgetAddRequest, HomeWidgetsRead

router = APIRouter()


@router.post("/widgets")
async def add_widget(
    payload: HomeWidgetAddRequest,
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> HomeWidgetsRead:
    workspace, _membership = workspace_context
    return await add_home_widget(
        db, actor=actor, workspace=workspace, artifact_id=payload.artifact_id
    )
