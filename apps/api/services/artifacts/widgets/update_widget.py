# apps/api/services/artifacts/widgets/update_widget.py

"""Saves a new widget version, keeping whatever the caller leaves out."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.agent import Agent
from models.agent_run import AgentRun
from models.artifacts import Artifact, ArtifactRevision
from models.conversation import Conversation
from models.workspace import Workspace
from services.artifacts.get_version_content import get_version_content
from services.artifacts.update_artifact import update_artifact
from services.artifacts.utils import get_artifact_revision, get_artifact_row
from services.artifacts.widgets.schemas import (
    WidgetPrompt,
    WidgetSettings,
    WidgetSize,
    WidgetSlot,
    WidgetSource,
    read_widget_settings,
)


async def update_widget(
    db: AsyncSession,
    *,
    workspace: Workspace,
    artifact_id: UUID,
    content: str | None = None,
    title: str | None = None,
    size: WidgetSize | None = None,
    slots: list[WidgetSlot] | None = None,
    sources: list[WidgetSource] | None = None,
    prompts: list[WidgetPrompt] | None = None,
    agent: Agent | None = None,
    conversation: Conversation | None = None,
    run: AgentRun | None = None,
    actor_user_id: UUID | None = None,
) -> tuple[Artifact, ArtifactRevision]:
    """Gives the widget a new version. An empty list removes its slots, sources, or prompts."""
    given = {"size": size, "slots": slots, "sources": sources, "prompts": prompts}
    changes = {name: value for name, value in given.items() if value is not None}
    if content is None and title is None and not changes:
        raise AppValidationError(
            "Give the content, title, size, slots, sources, or prompts to change"
        )
    # The lock covers the read and the save, so two edits at once can't undo each other's settings.
    artifact = await get_artifact_row(
        db,
        workspace_id=workspace.id,
        artifact_id=artifact_id,
        for_update=True,
        workspace_only=True,
    )
    if artifact.artifact_type != "widget":
        raise AppValidationError(
            "That artifact isn't a widget. Use update_artifact to change it.", field="artifact_id"
        )
    if artifact.current_version_id is None:
        raise RuntimeError("Artifact has no current revision")
    current = await get_artifact_revision(
        db, artifact=artifact, version_id=artifact.current_version_id
    )
    widget = read_widget_settings(current) or WidgetSettings(size="small")
    # Built again rather than copied, so the checks between settings run.
    widget = WidgetSettings(**{**dict(widget), **changes})
    if content is None:
        stored = await get_version_content(db, artifact=artifact, version_id=current.id)
        content = stored.content or ""
    return await update_artifact(
        db,
        workspace=workspace,
        artifact_id=artifact.id,
        content=content,
        title=title,
        agent=agent,
        conversation=conversation,
        run=run,
        actor_user_id=actor_user_id,
        widget=widget,
    )
