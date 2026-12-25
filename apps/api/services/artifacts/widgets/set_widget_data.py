# apps/api/services/artifacts/widgets/set_widget_data.py

"""Saves the data an agent worked out to one of a widget's slots."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.agent import Agent
from models.agent_run import AgentRun
from models.artifacts import Artifact, ArtifactRevision, LiveDataSnapshot
from models.workspace import Workspace
from services.artifacts.utils import get_artifact_revision, get_artifact_row
from services.artifacts.widgets.schemas import read_widget_settings
from services.artifacts.widgets.utils import clean_widget_data, widget_data_bytes

MAX_SLOT_DATA_BYTES = 65_536


async def set_widget_data(
    db: AsyncSession,
    *,
    workspace: Workspace,
    artifact_id: UUID,
    key: str,
    data: dict[str, Any] | list[Any],
    agent: Agent | None = None,
    run: AgentRun | None = None,
) -> tuple[Artifact, ArtifactRevision, datetime]:
    """Replaces what the slot holds. The widget's content and version stay as they are."""
    artifact = await get_artifact_row(
        db, workspace_id=workspace.id, artifact_id=artifact_id, workspace_only=True
    )
    if artifact.artifact_type != "widget" or artifact.current_version_id is None:
        raise AppValidationError("That artifact isn't a widget.", field="artifact_id")
    revision = await get_artifact_revision(
        db, artifact=artifact, version_id=artifact.current_version_id
    )
    settings = read_widget_settings(revision)
    slot_keys = [slot.key for slot in settings.slots] if settings is not None else []
    if key not in slot_keys:
        raise AppValidationError(
            f"This widget has no slot named {key[:40]!r}. "
            + (
                f"Its slots: {', '.join(slot_keys)}."
                if slot_keys
                else "Add one with update_widget first."
            ),
            field="key",
        )
    payload = clean_widget_data(data)
    if widget_data_bytes(payload) > MAX_SLOT_DATA_BYTES:
        raise AppValidationError(
            f"The data is over the limit of {MAX_SLOT_DATA_BYTES:,} bytes. "
            "Save only what the widget shows.",
            field="data",
        )
    saved_at = datetime.now(UTC)
    changes = {
        "payload": payload,
        "saved_at": saved_at,
        "written_by_agent_id": agent.id if agent is not None else None,
        "written_by_run_id": run.id if run is not None else None,
    }
    await db.execute(
        insert(LiveDataSnapshot)
        .values(workspace_id=workspace.id, artifact_id=artifact.id, source_key=key, **changes)
        .on_conflict_do_update(constraint="uq_live_data_snapshots_source", set_=changes)
    )
    return artifact, revision, saved_at
