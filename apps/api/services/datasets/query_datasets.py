# apps/api/services/datasets/query_datasets.py

"""Runs read-only SQL over the datasets of one conversation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from core.settings import settings
from services.compute.domain import StoredInput
from services.datasets.list_datasets import list_conversation_datasets
from services.datasets.runner import run_query
from services.datasets.utils import dataset_storage_ref, merge_taint_sources
from services.datasets.worker import DatasetQueryError

_WORD = re.compile(r"[a-z_][a-z0-9_]*")
# DuckDB's catalog error for a table the query names but the worker didn't load.
_UNKNOWN_TABLE = "Table with name"


@dataclass(frozen=True)
class DatasetQueryResult:
    """Query rows, the aliases the SQL mentions, and the untrusted sources of those datasets."""

    columns: list[str]
    rows: list[dict[str, Any]]
    truncated: bool
    datasets_used: list[str]
    taint_sources: list[dict[str, str]]


async def query_conversation_datasets(
    db: AsyncSession,
    *,
    workspace_id: UUID,
    conversation_id: UUID,
    sql: str,
    params: list[Any] | dict[str, Any] | None = None,
    limit: int,
) -> DatasetQueryResult:
    """Runs one read-only query over the conversation's datasets that the SQL mentions.

    Only this conversation's unexpired datasets are ever loaded, so SQL can't reach
    another conversation's or workspace's data.
    """
    active = await list_conversation_datasets(
        db, workspace_id=workspace_id, conversation_id=conversation_id
    )
    # DuckDB table names ignore case. A word that matches an alias loads that dataset,
    # even when it is a column or text, which costs time and never widens access.
    words = set(_WORD.findall(sql.lower()))
    datasets = [dataset for dataset in active if dataset.alias in words]
    taint_sources = merge_taint_sources(*(dataset.taint_sources for dataset in datasets))
    # Ends the read transaction, so no connection waits on the query.
    await db.commit()
    try:
        result = await run_query(
            sql,
            workspace_id=workspace_id,
            datasets=[
                (dataset.alias, StoredInput(dataset_storage_ref(dataset), dataset.size_bytes))
                for dataset in datasets
            ],
            params=params,
            max_rows=min(limit, settings.AGENT_DATASET_QUERY_MAX_ROWS),
            max_bytes=settings.AGENT_DATASET_QUERY_MAX_BYTES,
        )
    except DatasetQueryError as exc:
        message = exc.message
        if _UNKNOWN_TABLE in message:
            aliases = ", ".join(dataset.alias for dataset in active) or "none"
            message = f"{message.splitlines()[0]} The datasets in this conversation are: {aliases}."
        raise DatasetQueryError(message, taint_sources=taint_sources) from None
    return DatasetQueryResult(
        columns=result.columns,
        rows=result.rows,
        truncated=result.truncated,
        datasets_used=[dataset.alias for dataset in datasets],
        taint_sources=taint_sources,
    )
