# apps/api/services/home/add_home_widget.py

"""Adds a widget to the end of the caller's Home."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import NotFoundError
from models.user import User
from models.workspace import Workspace
from services.home.list_home_widgets import list_home_widgets
from services.home.schemas import HomeWidgetEntry, HomeWidgetsRead
from services.home.utils import (
    get_visible_widgets,
    lock_own_membership,
    read_home_layout,
    write_home_layout,
)


async def add_home_widget(
    db: AsyncSession, *, actor: User, workspace: Workspace, artifact_id: UUID
) -> HomeWidgetsRead:
    """Adds the widget at the size it was built for. One already on Home stays as it is."""
    membership = await lock_own_membership(db, actor=actor, workspace=workspace)
    stored = read_home_layout(membership, workspace)
    widgets = await get_visible_widgets(
        db,
        workspace_id=workspace.id,
        artifact_ids=[artifact_id, *(entry.artifact_id for entry in stored)],
    )
    if artifact_id not in widgets:
        raise NotFoundError("Widget not found", resource_type="artifact")
    # Entries whose widget is gone are dropped here, so they don't count towards the limit.
    entries = [entry for entry in stored if entry.artifact_id in widgets]
    if all(entry.artifact_id != artifact_id for entry in entries):
        _artifact, settings = widgets[artifact_id]
        entries.append(HomeWidgetEntry(artifact_id=artifact_id, size=settings.size))
        write_home_layout(membership, entries)
        await db.flush()
    return await list_home_widgets(db, actor=actor, workspace=workspace, membership=membership)
