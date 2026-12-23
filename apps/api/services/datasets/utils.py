# apps/api/services/datasets/utils.py

"""Aliases, storage references, summaries, and taint sources shared by the dataset services."""

from __future__ import annotations

import re
from collections.abc import Container, Iterable, Mapping
from typing import Any
from uuid import UUID

from models.conversation_dataset import ConversationDataset
from services.datasets.rows import TAINT_SOURCE_LIMIT
from services.storage.domain import StorageBucket, StorageObjectRef, make_storage_object_ref

_ALIAS_MAX_CHARS = 64
_NOT_ALIAS_CHARS = re.compile(r"[^a-z0-9]+")
_REPORT_TOOL_SUFFIXES = (
    "_run_report",
    "_run_insights",
    "_run_query",
    "_query_search_analytics",
)


def dataset_storage_ref(dataset: ConversationDataset) -> StorageObjectRef:
    return make_storage_object_ref(StorageBucket.PRIVATE, dataset.storage_key)


def new_dataset_ref(
    workspace_id: UUID, conversation_id: UUID, dataset_id: UUID
) -> StorageObjectRef:
    return make_storage_object_ref(
        StorageBucket.PRIVATE,
        f"workspaces/{workspace_id}/conversations/{conversation_id}/datasets/{dataset_id}.parquet",
    )


def dataset_alias(raw: str) -> str:
    """Returns a tool name, file name, or requested alias as a lowercase SQL table name."""
    alias = _NOT_ALIAS_CHARS.sub("_", raw.strip().lower()).strip("_") or "dataset"
    if alias[0].isdigit():
        alias = f"ds_{alias}"
    return alias[:_ALIAS_MAX_CHARS]


def unused_dataset_alias(raw: str, used: Container[str]) -> str:
    """Returns the alias for `raw`, numbered when the conversation already uses it."""
    alias = dataset_alias(raw)
    for suffix in _REPORT_TOOL_SUFFIXES:
        # A report tool's table reads better as `google_ads_report` than as the tool name.
        if alias.endswith(suffix):
            alias = f"{alias.removesuffix(suffix)}_report"
            break
    candidate, number = alias, 2
    while candidate in used:
        ending = f"_{number}"
        candidate, number = f"{alias[: _ALIAS_MAX_CHARS - len(ending)]}{ending}", number + 1
    return candidate


def summarize_dataset(dataset: ConversationDataset) -> dict[str, Any]:
    """Returns what the dataset list tells the model about one dataset.

    Column names and metadata of untrusted content are left out, so the list itself stays
    trusted. `incomplete` is still given for them.
    """
    return {
        "dataset_id": str(dataset.id),
        "alias": dataset.alias,
        "tool_name": dataset.tool_name,
        "row_count": dataset.row_count,
        "size_bytes": dataset.size_bytes,
        "columns": None if dataset.tainted else dataset.schema_json,
        "metadata": None if dataset.tainted else dataset.metadata_json,
        "incomplete": dataset_is_incomplete(dataset),
        "tainted": dataset.tainted,
        "created_at": dataset.created_at.isoformat(),
    }


def dataset_is_incomplete(dataset: ConversationDataset) -> bool:
    """Returns whether the saved report stopped at a row limit or lost an account."""
    metadata = dataset.metadata_json
    accounts = metadata.get("accounts")
    return bool(
        metadata.get("errors")
        or metadata.get("truncated") is True
        or any(
            isinstance(account, Mapping) and account.get("truncated") is True
            for account in (accounts if isinstance(accounts, list) else ())
        )
    )


def merge_taint_sources(*groups: Iterable[Mapping[str, Any]]) -> list[dict[str, str]]:
    """Returns the distinct sources of several groups, up to the limit a dataset keeps."""
    merged = dict.fromkeys(
        (source["source_kind"], source["source_ref"]) for group in groups for source in group
    )
    return [
        {"source_kind": kind, "source_ref": ref} for kind, ref in list(merged)[:TAINT_SOURCE_LIMIT]
    ]
