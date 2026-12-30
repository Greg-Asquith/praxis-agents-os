# apps/api/routes/artifacts/get_artifact_action.py

"""Report how one change that an HTML Artifact asked for stands, for the caller who started it."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep
from services.artifacts.get_artifact_action import get_artifact_action
from services.artifacts.widgets.schemas import ArtifactActionResult

router = APIRouter()


# A POST, because a change that went through clears the answers saved for the Artifact.
@router.post("/{artifact_id}/actions/{run_id}")
async def read_action(
    artifact_id: Annotated[UUID, Path()],
    run_id: Annotated[UUID, Path()],
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> ArtifactActionResult:
    workspace, _membership = workspace_context
    return await get_artifact_action(
        db, actor=actor, workspace=workspace, artifact_id=artifact_id, run_id=run_id
    )
