# apps/api/routes/home/get_widget_data.py

"""Read the data behind one key of a widget."""

from uuid import UUID

from fastapi import APIRouter

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep
from services.artifacts.widgets.schemas import WidgetDataRead, WidgetDataRequest
from services.home import get_widget_data

router = APIRouter()


@router.post("/widgets/{artifact_id}/data")
async def read_widget_data(
    artifact_id: UUID,
    payload: WidgetDataRequest,
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> WidgetDataRead:
    workspace, membership = workspace_context
    return await get_widget_data(
        db,
        actor=actor,
        workspace=workspace,
        membership=membership,
        artifact_id=artifact_id,
        request=payload,
    )
