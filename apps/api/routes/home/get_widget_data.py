# apps/api/routes/home/get_widget_data.py

"""Read the data saved for one key of a widget."""

from uuid import UUID

from fastapi import APIRouter

from core.dependencies import AsyncDbSessionDep, CurrentWorkspaceDep
from services.artifacts.widgets.schemas import WidgetDataRead, WidgetDataRequest
from services.home import get_widget_data

router = APIRouter()


@router.post("/widgets/{artifact_id}/data")
async def read_widget_data(
    artifact_id: UUID,
    payload: WidgetDataRequest,
    db: AsyncDbSessionDep,
    workspace_context: CurrentWorkspaceDep,
) -> WidgetDataRead:
    workspace, _membership = workspace_context
    return await get_widget_data(
        db,
        workspace=workspace,
        artifact_id=artifact_id,
        version_id=payload.version_id,
        key=payload.key,
    )
