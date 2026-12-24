# apps/api/services/artifacts/widgets/sweep_orphaned_live_data.py

"""Deletes saved widget data that no widget shows any more."""

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.artifacts import Artifact, ArtifactRevision, LiveDataSnapshot


async def sweep_orphaned_live_data(db: AsyncSession) -> None:
    """Keeps a row only while a live widget's current version declares its slot."""
    declared = func.jsonb_build_object(
        "slots",
        func.jsonb_build_array(func.jsonb_build_object("key", LiveDataSnapshot.source_key)),
    )
    in_use = (
        select(Artifact.id)
        .join(ArtifactRevision, ArtifactRevision.id == Artifact.current_version_id)
        .where(
            Artifact.id == LiveDataSnapshot.artifact_id,
            Artifact.deleted.is_(False),
            ArtifactRevision.live_settings.contains(declared),
        )
        .correlate(LiveDataSnapshot)
        .exists()
    )
    await db.execute(
        delete(LiveDataSnapshot).where(~in_use).execution_options(synchronize_session=False)
    )
