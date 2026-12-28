# apps/api/routes/artifacts/get_artifact_data.py

"""Read the data behind one key of an HTML Artifact."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep
from services.artifacts.get_artifact_data import get_artifact_data
from services.artifacts.widgets.schemas import ArtifactDataRequest, WidgetDataRead

router = APIRouter()


@router.post("/{artifact_id}/data")
async def read_artifact_data(
    payload: ArtifactDataRequest,
    artifact_id: Annotated[UUID, Path()],
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> WidgetDataRead:
    workspace, _membership = workspace_context
    return await get_artifact_data(
        db, actor=actor, workspace=workspace, artifact_id=artifact_id, request=payload
    )
