# apps/api/services/artifacts/widgets/sweep_orphaned_live_data.py

"""Deletes saved widget data that no widget shows any more."""

from typing import Any

from sqlalchemy import ColumnElement, case, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.artifacts import Artifact, ArtifactRevision, LiveDataSnapshot


def _declares(name: str, *fields: Any) -> ColumnElement[bool]:
    """Checks the current version's settings for an item with this row's key."""
    item = func.jsonb_build_object("key", LiveDataSnapshot.source_key, *fields)
    return ArtifactRevision.live_settings.contains(
        func.jsonb_build_object(name, func.jsonb_build_array(item))
    )


async def sweep_orphaned_live_data(db: AsyncSession) -> None:
    """Keeps a row only while a live widget's current version declares its slot or choice."""
    choice = func.jsonb_build_object("value", LiveDataSnapshot.option)
    switch = func.jsonb_build_object("options", func.jsonb_build_array(choice))
    # A slot's row has no connection and no person. A source's row has one or both.
    declared = case(
        (
            LiveDataSnapshot.connection_id.is_(None) & LiveDataSnapshot.user_id.is_(None),
            _declares("slots"),
        ),
        (LiveDataSnapshot.option == "", _declares("sources")),
        else_=_declares("sources", "switch", switch),
    )
    in_use = (
        select(Artifact.id)
        .join(ArtifactRevision, ArtifactRevision.id == Artifact.current_version_id)
        .where(
            Artifact.id == LiveDataSnapshot.artifact_id,
            Artifact.deleted.is_(False),
            declared,
        )
        .correlate(LiveDataSnapshot)
        .exists()
    )
    await db.execute(
        delete(LiveDataSnapshot).where(~in_use).execution_options(synchronize_session=False)
    )
