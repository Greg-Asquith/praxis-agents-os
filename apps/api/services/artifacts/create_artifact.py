# apps/api/services/artifacts/create_artifact.py

"""Create an artifact and its first immutable revision."""

from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.agent import Agent
from models.agent_run import AgentRun
from models.artifacts import Artifact, ArtifactRevision
from models.conversation import Conversation
from models.workspace import Workspace
from services.artifacts.domain import ARTIFACT_EXTENSIONS, ARTIFACT_STORAGE_CONTENT_TYPES
from services.artifacts.utils import (
    ArtifactRevisionActor,
    artifact_content_hash,
    artifact_revision_object_key,
    artifact_revision_ref,
    validate_artifact_content,
)
from services.artifacts.widgets import validate_widget_content
from services.artifacts.widgets.schemas import ArtifactSettings, WidgetSettings
from services.artifacts.widgets.validate_artifact_document import validate_artifact_document
from services.storage.factory import get_storage_provider
from services.storage.utils import put_new_object_with_cleanup


async def create_artifact(
    db: AsyncSession,
    *,
    workspace: Workspace,
    title: str,
    artifact_type: str,
    content: str,
    agent: Agent | None = None,
    conversation: Conversation | None = None,
    run: AgentRun | None = None,
    actor_user_id: UUID | None = None,
    widget: WidgetSettings | None = None,
    live: ArtifactSettings | None = None,
) -> tuple[Artifact, ArtifactRevision]:
    """Saves the Artifact and its first version.

    Args:
        widget: The settings of a widget. Required for that type, and refused for any other.
        live: What an HTML Artifact reads and offers. Refused for any other type.
    """
    if (artifact_type == "widget") != (widget is not None):
        raise AppValidationError(
            "A widget needs a size, and only a widget has one", field="artifact_type"
        )
    if live is not None and artifact_type != "html":
        raise AppValidationError(
            "Only an html artifact can have data sources, slots, prompts, actions, or model calls",
            field="artifact_type",
        )
    # An Artifact that declares nothing is a plain page, with no settings.
    stored_settings = widget.stored() if widget else live.stored() if live else None
    if widget is not None:
        data = validate_widget_content(title=title, content=content, widget=widget)
    elif live is not None and stored_settings is not None:
        data = validate_artifact_document(title=title, content=content, settings=live)
    else:
        data = validate_artifact_content(
            artifact_type=artifact_type,
            title=title,
            content=content,
        )
    actor = ArtifactRevisionActor(
        user_id=actor_user_id,
        agent_id=agent.id if agent is not None else None,
    )
    actor_columns = actor.columns()
    artifact_id = uuid4()
    extension = ARTIFACT_EXTENSIONS[artifact_type]
    artifact = Artifact(
        id=artifact_id,
        workspace_id=workspace.id,
        agent_id=agent.id if agent is not None else None,
        conversation_id=conversation.id if conversation is not None else None,
        run_id=run.id if run is not None else None,
        current_version_id=None,
        artifact_type=artifact_type,
        title=title.strip(),
    )
    db.add(artifact)
    await db.flush()

    revision_id = uuid4()
    object_key = artifact_revision_object_key(
        workspace.id,
        artifact.id,
        revision_id,
        extension,
    )
    revision = ArtifactRevision(
        id=revision_id,
        artifact_id=artifact.id,
        workspace_id=workspace.id,
        revision_number=1,
        revision_kind="create",
        content_type=ARTIFACT_STORAGE_CONTENT_TYPES[artifact_type],
        extension=extension,
        size_bytes=len(data),
        content_hash=artifact_content_hash(data),
        object_key=object_key,
        live_settings=stored_settings,
        **actor_columns,
    )
    db.add(revision)
    await db.flush()
    artifact.current_version_id = revision.id
    await db.flush()
    await db.refresh(artifact)
    await put_new_object_with_cleanup(
        get_storage_provider(),
        artifact_revision_ref(object_key),
        data,
        content_type=ARTIFACT_STORAGE_CONTENT_TYPES[artifact_type],
    )
    return artifact, revision
