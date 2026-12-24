# apps/api/services/home/get_widget_data.py

"""Reads the data saved to one of a widget's slots."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import NotFoundError
from models.artifacts import LiveDataSnapshot
from models.workspace import Workspace
from services.artifacts.utils import get_artifact_revision, get_artifact_row
from services.artifacts.widgets.schemas import WidgetDataRead, read_widget_settings


async def get_widget_data(
    db: AsyncSession, *, workspace: Workspace, artifact_id: UUID, version_id: UUID, key: str
) -> WidgetDataRead:
    """Returns the latest data for a slot this version declares.

    Any member can read a slot, because an agent wrote it to a widget they can already open.
    """
    artifact = await get_artifact_row(
        db, workspace_id=workspace.id, artifact_id=artifact_id, workspace_only=True
    )
    revision = await get_artifact_revision(db, artifact=artifact, version_id=version_id)
    settings = read_widget_settings(revision)
    if settings is None or all(slot.key != key for slot in settings.slots):
        raise NotFoundError("This widget has no such data", resource_type="artifact")
    snapshot = await db.scalar(
        select(LiveDataSnapshot).where(
            LiveDataSnapshot.workspace_id == workspace.id,
            LiveDataSnapshot.artifact_id == artifact.id,
            LiveDataSnapshot.source_key == key,
            LiveDataSnapshot.option == "",
            LiveDataSnapshot.connection_id.is_(None),
            LiveDataSnapshot.user_id.is_(None),
        )
    )
    return WidgetDataRead(
        data=snapshot.payload if snapshot is not None else None,
        saved_at=snapshot.saved_at if snapshot is not None else None,
    )
