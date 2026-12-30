# apps/api/services/artifacts/get_artifact_action.py

"""Reports how one change that an Artifact asked for stands, to the person who started it."""

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import NotFoundError
from models.agent_run import AgentRun
from models.artifacts import LiveDataSnapshot
from models.user import User
from models.workspace import Workspace
from services.agent_runs.domain import RUN_TRIGGER_ARTIFACT
from services.agents.runtime.artifact_call import artifact_call_for_run
from services.artifacts.widgets.run_artifact_call import read_action_result
from services.artifacts.widgets.schemas import ArtifactActionResult


async def get_artifact_action(
    db: AsyncSession, *, actor: User, workspace: Workspace, artifact_id: UUID, run_id: UUID
) -> ArtifactActionResult:
    """Returns a status and nothing the tool returned.

    Implements "Actions" in docs/architecture/artifacts-that-use-tools.md. A change that went
    through deletes the answers saved for the Artifact's sources, so each reads again.

    Raises:
        NotFoundError: For a run of another person, workspace, or Artifact, or one that isn't
            an action.
    """
    run = await db.scalar(
        select(AgentRun)
        .where(
            AgentRun.id == run_id,
            AgentRun.workspace_id == workspace.id,
            AgentRun.user_id == actor.id,
            AgentRun.trigger == RUN_TRIGGER_ARTIFACT,
        )
        .execution_options(populate_existing=True)
    )
    call = artifact_call_for_run(run) if run is not None else None
    if run is None or call is None or call.kind != "action" or call.artifact_id != str(artifact_id):
        raise NotFoundError("This Artifact has no such action", resource_type="artifact")
    result = await read_action_result(db, run)
    if result.status == "done":
        # A slot's row has no hash and stays: only an agent changes what a slot holds.
        await db.execute(
            delete(LiveDataSnapshot).where(
                LiveDataSnapshot.workspace_id == workspace.id,
                LiveDataSnapshot.artifact_id == artifact_id,
                LiveDataSnapshot.source_hash.is_not(None),
            )
        )
    return result
