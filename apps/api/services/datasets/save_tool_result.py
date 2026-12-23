# apps/api/services/datasets/save_tool_result.py

"""Saves the rows of a long tool result as a dataset, for a script to query."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from models.conversation_dataset import ConversationDataset
from services.datasets.create_dataset import create_dataset
from services.datasets.rows import extract_dataset_rows
from services.datasets.utils import merge_taint_sources

if TYPE_CHECKING:
    from services.agents.runtime.context import RuntimeDeps


@dataclass(frozen=True)
class SavedToolResult:
    """A dataset and the description a script gets in place of its rows."""

    dataset: ConversationDataset
    description: dict[str, Any]


async def save_tool_result_dataset(
    deps: RuntimeDeps,
    *,
    tool_name: str,
    tool_call_id: str,
    value: Mapping[str, Any],
    list_path: str,
    taint_sources: Sequence[Mapping[str, str]],
) -> SavedToolResult | None:
    """Saves the row list a tool declares, or returns None when it holds no rows.

    `taint_sources` adds to the sources of the untrusted values in the result.
    """
    extracted = await asyncio.to_thread(extract_dataset_rows, value, list_path=list_path)
    if not extracted.rows:
        return None
    created = await create_dataset(
        deps.db,
        workspace_id=deps.workspace.id,
        conversation_id=deps.conversation.id,
        run_id=deps.run.id,
        tool_call_id=tool_call_id,
        tool_name=tool_name,
        rows=extracted.rows,
        taint_sources=merge_taint_sources(extracted.taint_sources, taint_sources),
        metadata=extracted.kept_metadata,
    )
    dataset = created.dataset
    return SavedToolResult(
        dataset,
        {
            "dataset": True,
            "dataset_id": str(dataset.id),
            "alias": dataset.alias,
            "row_count": dataset.row_count,
            "columns": dataset.schema_json,
            "sample_rows": created.sample_rows,
            "errors": extracted.errors,
            "metadata": extracted.metadata,
            "hint": (
                f"All {dataset.row_count:,} rows are saved as the dataset `{dataset.alias}`. "
                "Read them with `query_datasets`, using the alias as the table name. Totals and "
                "notes that came beside the rows are in `metadata`."
            ),
        },
    )
