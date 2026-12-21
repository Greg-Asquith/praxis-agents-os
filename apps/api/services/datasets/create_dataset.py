# apps/api/services/datasets/create_dataset.py

"""Saves row records as a dataset of a conversation."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.conversation_dataset import ConversationDataset
from services.datasets.rows import encode_ndjson_rows, sample_dataset_rows
from services.datasets.save_parquet_dataset import save_parquet_dataset
from services.datasets.worker import get_dataset_worker_pool


@dataclass(frozen=True)
class CreatedDataset:
    dataset: ConversationDataset
    sample_rows: list[dict[str, Any]]


async def create_dataset(
    db: AsyncSession,
    *,
    workspace_id: UUID,
    conversation_id: UUID,
    run_id: UUID | None,
    tool_call_id: str | None,
    tool_name: str,
    rows: Sequence[Mapping[str, Any]],
    alias: str | None = None,
    taint_sources: Sequence[Mapping[str, str]] = (),
    metadata: Mapping[str, Any] | None = None,
) -> CreatedDataset:
    """Converts row records to Parquet and saves them as a dataset of the conversation."""
    if not rows:
        raise AppValidationError("A dataset needs at least one row.")
    # Encoding a long report takes long enough to hold up other requests.
    ndjson = await asyncio.to_thread(encode_ndjson_rows, rows)
    dataset = await save_parquet_dataset(
        db,
        workspace_id=workspace_id,
        conversation_id=conversation_id,
        run_id=run_id,
        tool_call_id=tool_call_id,
        tool_name=tool_name,
        parquet=await get_dataset_worker_pool().ingest_rows(ndjson),
        alias=alias,
        default_alias=tool_name,
        taint_sources=taint_sources,
        metadata=metadata,
    )
    return CreatedDataset(dataset, sample_dataset_rows(rows))
