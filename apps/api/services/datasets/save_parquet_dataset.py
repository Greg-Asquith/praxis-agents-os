# apps/api/services/datasets/save_parquet_dataset.py

"""Adds the row that makes a stored Parquet table a dataset of a conversation."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from core.settings import settings
from models.conversation_dataset import ConversationDataset
from services.datasets.runner import StoredParquet
from services.datasets.utils import (
    dataset_alias,
    merge_taint_sources,
    new_dataset_ref,
    unused_dataset_alias,
)
from services.storage.factory import get_storage_provider
from services.storage.utils import discard_object

_MIB = 1024 * 1024


async def save_parquet_dataset(
    db: AsyncSession,
    *,
    dataset_id: UUID,
    workspace_id: UUID,
    conversation_id: UUID,
    run_id: UUID | None,
    tool_call_id: str | None,
    tool_name: str,
    parquet: StoredParquet,
    alias: str | None,
    default_alias: str,
    taint_sources: Sequence[Mapping[str, str]],
    metadata: Mapping[str, Any] | None,
) -> ConversationDataset:
    """Adds the dataset row of a table already stored under `dataset_id`.

    A table that passes the conversation's limits, or whose row can't be added, is
    deleted from storage. A requested `alias` replaces the dataset that already has it. Without one, the
    dataset gets an unused alias based on `default_alias`.
    """
    ref = new_dataset_ref(workspace_id, conversation_id, dataset_id)
    try:
        now = datetime.now(UTC)
        named = (
            await db.scalars(
                select(ConversationDataset).where(
                    ConversationDataset.workspace_id == workspace_id,
                    ConversationDataset.conversation_id == conversation_id,
                    ConversationDataset.alias.is_not(None),
                )
            )
        ).all()
        active = {item.alias: item for item in named if item.expires_at > now}
        alias = dataset_alias(alias) if alias else unused_dataset_alias(default_alias, active)
        _check_limits([item for name, item in active.items() if name != alias], parquet.size_bytes)
        dataset = ConversationDataset(
            id=dataset_id,
            workspace_id=workspace_id,
            conversation_id=conversation_id,
            run_id=run_id,
            tool_call_id=tool_call_id,
            tool_name=tool_name,
            alias=alias,
            storage_key=ref.key,
            row_count=parquet.row_count,
            size_bytes=parquet.size_bytes,
            schema_json=parquet.schema,
            taint_sources=merge_taint_sources(taint_sources),
            metadata_json=dict(metadata or {}),
            expires_at=now + timedelta(days=settings.AGENT_DATASET_TTL_DAYS),
        )
        # An expired dataset keeps its alias until the sweep, so look past the active ones.
        if replaced := next((item for item in named if item.alias == alias), None):
            # The sweep deletes the old object, so a rollback here can't lose its rows.
            replaced.alias = None
            replaced.expires_at = min(replaced.expires_at, now)
            await db.flush()
        db.add(dataset)
        await db.flush()
    except BaseException:
        await discard_object(get_storage_provider(), ref)
        raise
    return dataset


def _check_limits(kept: Sequence[ConversationDataset], added_bytes: int) -> None:
    if len(kept) >= settings.AGENT_DATASET_MAX_PER_CONVERSATION:
        raise AppValidationError(
            f"This conversation reached its limit of "
            f"{settings.AGENT_DATASET_MAX_PER_CONVERSATION} datasets. Save over an existing "
            "alias, or start a new conversation."
        )
    if (
        sum(item.size_bytes for item in kept) + added_bytes
        > settings.AGENT_DATASET_MAX_CONVERSATION_BYTES
    ):
        raise AppValidationError(
            f"This conversation reached its dataset storage limit of "
            f"{settings.AGENT_DATASET_MAX_CONVERSATION_BYTES // _MIB} MiB. Narrow the report, "
            "or start a new conversation."
        )
