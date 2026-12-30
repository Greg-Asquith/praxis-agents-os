# apps/api/routes/artifacts/run_artifact_model_call.py

"""Answer one declared model call of an HTML Artifact for the caller."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path

from core.dependencies import (
    AsyncDbSessionDep,
    CurrentUserDep,
    CurrentWorkspaceDep,
    require_editor,
)
from services.artifacts.run_artifact_model_call import run_artifact_model_call
from services.artifacts.widgets.schemas import ArtifactModelRequest, ArtifactModelResult

router = APIRouter(dependencies=[Depends(require_editor)])


@router.post("/{artifact_id}/model")
async def run_model_call(
    payload: ArtifactModelRequest,
    artifact_id: Annotated[UUID, Path()],
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> ArtifactModelResult:
    workspace, _membership = workspace_context
    return await run_artifact_model_call(
        db, actor=actor, workspace=workspace, artifact_id=artifact_id, request=payload
    )
