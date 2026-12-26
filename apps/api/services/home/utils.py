# apps/api/services/home/utils.py

"""Shared Home layout helpers."""

import logging
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.artifacts import Artifact, ArtifactRevision
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.artifacts.widgets.schemas import WidgetSettings, read_widget_settings
from services.home.schemas import MAX_HOME_WIDGETS, HomeWidgetEntry
from services.workspaces.utils import READ_ROLES, require_workspace_role

logger = logging.getLogger(__name__)


async def lock_own_membership(
    db: AsyncSession, *, actor: User, workspace: Workspace
) -> WorkspaceMembership:
    """Returns the caller's membership locked, so two layout changes at once can't drop one."""
    _workspace, membership = await require_workspace_role(
        db, actor=actor, workspace_id=workspace.id, allowed_roles=READ_ROLES
    )
    await db.refresh(membership, with_for_update=True)
    return membership


def read_home_layout(
    membership: WorkspaceMembership, workspace: Workspace
) -> list[HomeWidgetEntry]:
    """Returns the member's own layout, or the workspace default until they first change theirs.

    Entries stay in order. Any that can't be read is left out.
    """
    source = workspace if follows_workspace_default(membership) else membership
    stored = workspace.default_home_widgets if source is workspace else membership.home_widgets
    entries: list[HomeWidgetEntry] = []
    for raw in stored or []:
        try:
            entries.append(HomeWidgetEntry.model_validate(raw))
        except ValidationError:
            logger.warning("Unreadable Home widget entry on %s %s", source.__tablename__, source.id)
    return entries


def follows_workspace_default(membership: WorkspaceMembership) -> bool:
    """An empty list is a member's own choice to have no widgets, so only null follows."""
    return membership.home_widgets is None


def write_home_layout(membership: WorkspaceMembership, entries: list[HomeWidgetEntry]) -> None:
    if len(entries) > MAX_HOME_WIDGETS:
        raise AppValidationError(
            f"Home holds up to {MAX_HOME_WIDGETS} widgets. Remove one first.", field="items"
        )
    membership.home_widgets = [
        entry.model_dump(mode="json", exclude_defaults=True) for entry in entries
    ]


async def get_visible_widgets(
    db: AsyncSession, *, workspace_id: UUID, artifact_ids: list[UUID]
) -> dict[UUID, tuple[Artifact, WidgetSettings]]:
    """Returns the live widgets of this workspace among these IDs, with their current settings."""
    if not artifact_ids:
        return {}
    rows = await db.execute(
        select(Artifact, ArtifactRevision)
        .join(ArtifactRevision, ArtifactRevision.id == Artifact.current_version_id)
        .where(
            Artifact.id.in_(artifact_ids),
            Artifact.artifact_type == "widget",
            Artifact.scope == "workspace",
            Artifact.workspace_id == workspace_id,
            Artifact.deleted.is_(False),
        )
    )
    return {
        artifact.id: (artifact, settings)
        for artifact, revision in rows
        if (settings := read_widget_settings(revision)) is not None
    }
