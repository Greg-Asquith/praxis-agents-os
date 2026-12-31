# apps/api/services/home/list_home_widgets.py

"""Reads the caller's Home widgets, leaving out any that are gone."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.conversation import CONVERSATION_SOURCE_ARTIFACT, Conversation
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.artifacts.utils import can_edit_artifact
from services.artifacts.widgets.describe_widget import describe_widget
from services.home.schemas import HomeWidgetRead, HomeWidgetsRead
from services.home.utils import (
    follows_workspace_default,
    get_visible_widgets,
    read_home_layout,
)


async def list_home_widgets(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    membership: WorkspaceMembership,
) -> HomeWidgetsRead:
    entries = read_home_layout(membership, workspace)
    widgets = await get_visible_widgets(
        db, workspace_id=workspace.id, artifact_ids=[entry.artifact_id for entry in entries]
    )
    conversation_ids = {
        artifact.conversation_id
        for artifact, _settings in widgets.values()
        if artifact.conversation_id is not None
    }
    own_conversation_ids = (
        set(
            await db.scalars(
                select(Conversation.id).where(
                    Conversation.id.in_(conversation_ids),
                    Conversation.workspace_id == workspace.id,
                    Conversation.user_id == actor.id,
                    Conversation.deleted.is_(False),
                    # An Artifact run's conversation can't be opened.
                    Conversation.source != CONVERSATION_SOURCE_ARTIFACT,
                )
            )
        )
        if conversation_ids
        else set()
    )
    items = []
    for entry in entries:
        if entry.artifact_id not in widgets:
            continue
        artifact, settings = widgets[entry.artifact_id]
        described = describe_widget(settings)
        switched = [source.key for source in settings.sources if source.switch]
        items.append(
            HomeWidgetRead(
                artifact_id=artifact.id,
                title=artifact.title,
                current_version_id=artifact.current_version_id,
                size=entry.size,
                refresh_minutes=entry.refresh_minutes,
                # Leaves out choices for sources a newer version no longer has.
                options={key: entry.options[key] for key in switched if key in entry.options},
                conversation_id=(
                    artifact.conversation_id
                    if artifact.conversation_id in own_conversation_ids
                    else None
                ),
                can_edit=can_edit_artifact(artifact, actor=actor, membership=membership),
                slots=described.slots,
                sources=described.sources,
                prompts=described.prompts,
            )
        )
    return HomeWidgetsRead(
        items=items,
        source="workspace" if follows_workspace_default(membership) else "member",
        has_workspace_default=bool(workspace.default_home_widgets),
    )
