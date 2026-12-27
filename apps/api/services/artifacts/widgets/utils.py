# apps/api/services/artifacts/widgets/utils.py

"""Helpers for the data a widget or an Artifact shows."""

import json
import math
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.artifacts import Artifact, LiveDataSnapshot
from services.artifacts.widgets.schemas import WidgetDataRead


def clean_widget_data(value: Any) -> Any:
    """Drops what a JSONB column refuses: NUL, half a surrogate pair, and NaN."""
    if isinstance(value, str):
        return value.replace("\x00", "").encode("utf-8", "replace").decode()
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {clean_widget_data(str(key)): clean_widget_data(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [clean_widget_data(item) for item in value]
    return value


def widget_data_bytes(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False).encode())


async def get_slot_data(db: AsyncSession, *, artifact: Artifact, key: str) -> WidgetDataRead:
    """Returns what an agent last saved to a slot. Both fields are null before the first write."""
    snapshot = await db.scalar(
        select(LiveDataSnapshot).where(
            LiveDataSnapshot.workspace_id == artifact.workspace_id,
            LiveDataSnapshot.artifact_id == artifact.id,
            LiveDataSnapshot.source_key == key,
            LiveDataSnapshot.option == "",
            LiveDataSnapshot.connection_id.is_(None),
            LiveDataSnapshot.user_id.is_(None),
        )
    )
    if snapshot is None:
        return WidgetDataRead()
    return WidgetDataRead(data=snapshot.payload, saved_at=snapshot.saved_at)
