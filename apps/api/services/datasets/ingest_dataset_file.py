# apps/api/services/datasets/ingest_dataset_file.py

"""Loads a table file as a conversation dataset."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePath
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from models.conversation_dataset import ConversationDataset
from services.compute.domain import StoredInput
from services.datasets.runner import load_file
from services.datasets.save_parquet_dataset import save_parquet_dataset
from services.datasets.utils import new_dataset_ref
from services.datasets.worker import DatasetQueryError


@dataclass(frozen=True)
class IngestedDatasetFile:
    dataset: ConversationDataset
    sample_rows: list[dict[str, Any]]
    errors: list[dict[str, Any]]
    uncalculated_count: int


async def ingest_dataset_file(
    db: AsyncSession,
    *,
    workspace_id: UUID,
    conversation_id: UUID,
    run_id: UUID | None,
    tool_call_id: str | None,
    tool_name: str,
    file_name: str,
    file_format: str,
    source: StoredInput,
    source_ref: str,
    alias: str | None,
    args: dict[str, Any],
    metadata: Mapping[str, Any],
) -> IngestedDatasetFile:
    """Converts a stored CSV, TSV, workbook, or JSON file to a dataset of the conversation.

    The caller must have checked that the conversation can read `source`.
    File content is untrusted, so the dataset names the file as its taint source.
    `args` selects a sheet, range, header row, or JSON list.
    """
    taint_sources = [{"source_kind": "file", "source_ref": source_ref}]
    dataset_id = uuid4()
    try:
        ingested = await load_file(
            source,
            workspace_id=workspace_id,
            destination=new_dataset_ref(workspace_id, conversation_id, dataset_id),
            file_format=file_format,
            args=args,
        )
    except DatasetQueryError as exc:
        raise DatasetQueryError(exc.message, taint_sources=taint_sources) from None
    dataset = await save_parquet_dataset(
        db,
        dataset_id=dataset_id,
        workspace_id=workspace_id,
        conversation_id=conversation_id,
        run_id=run_id,
        tool_call_id=tool_call_id,
        tool_name=tool_name,
        parquet=ingested.parquet,
        alias=alias,
        default_alias=PurePath(file_name).stem,
        taint_sources=taint_sources,
        metadata={**metadata, **({"errors": ingested.errors} if ingested.errors else {})},
    )
    return IngestedDatasetFile(
        dataset, ingested.sample_rows, ingested.errors, ingested.uncalculated_count
    )
