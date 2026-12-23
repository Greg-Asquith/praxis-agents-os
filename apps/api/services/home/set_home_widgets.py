# apps/api/services/home/set_home_widgets.py

"""Replaces the caller's Home layout: order, sizes, and removals."""

from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.user import User
from models.workspace import Workspace
from services.home.list_home_widgets import list_home_widgets
from services.home.schemas import HomeWidgetEntry, HomeWidgetsRead
from services.home.utils import get_visible_widgets, lock_own_membership, write_home_layout


async def set_home_widgets(
    db: AsyncSession, *, actor: User, workspace: Workspace, items: list[HomeWidgetEntry]
) -> HomeWidgetsRead:
    """Changes the caller's own membership only. A display choice, so it isn't audited."""
    membership = await lock_own_membership(db, actor=actor, workspace=workspace)
    artifact_ids = [item.artifact_id for item in items]
    if len(set(artifact_ids)) != len(artifact_ids):
        raise AppValidationError("A widget can be on Home once", field="items")
    widgets = await get_visible_widgets(db, workspace_id=workspace.id, artifact_ids=artifact_ids)
    if len(widgets) != len(artifact_ids):
        raise AppValidationError("One of these widgets isn't available", field="items")
    write_home_layout(membership, items)
    await db.flush()
    return await list_home_widgets(db, actor=actor, workspace=workspace, membership=membership)
