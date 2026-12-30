# apps/api/routes/artifacts/run_artifact_action.py

"""Start one declared change of an HTML Artifact for the caller."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path

from core.dependencies import (
    AsyncDbSessionDep,
    CurrentUserDep,
    CurrentWorkspaceDep,
    require_editor,
)
from services.artifacts.run_artifact_action import run_artifact_action
from services.artifacts.widgets.schemas import ArtifactActionRequest, ArtifactActionResult

router = APIRouter(dependencies=[Depends(require_editor)])


@router.post("/{artifact_id}/actions")
async def run_action(
    payload: ArtifactActionRequest,
    artifact_id: Annotated[UUID, Path()],
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> ArtifactActionResult:
    workspace, _membership = workspace_context
    return await run_artifact_action(
        db, actor=actor, workspace=workspace, artifact_id=artifact_id, request=payload
    )
