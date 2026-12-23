# apps/api/services/datasets/runner.py

"""Runs dataset work in the compute service, or in this process's workers without one.

Both read and write storage objects, so callers don't depend on where the work runs.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import TypeAdapter, ValidationError

from core.exceptions.general import AppValidationError
from core.settings import settings
from services.compute import run_compute_operation
from services.compute.domain import ComputeError, ComputeResult, StoredInput, UploadTarget
from services.compute.utils import require_workspace_objects
from services.datasets.worker import (
    DatasetParquet,
    DatasetQueryError,
    DatasetWorkerBusyError,
    DatasetWorkerError,
    DatasetWorkerLimitError,
    DatasetWorkerTimeoutError,
    QueryRows,
    get_dataset_worker_pool,
)
from services.storage.domain import StorageObjectRef
from services.storage.factory import get_storage_provider
from services.storage.utils import discard_object, put_new_object_with_cleanup

_PARQUET_CONTENT_TYPE = "application/vnd.apache.parquet"


@dataclass(frozen=True)
class StoredParquet:
    """A table saved as a Parquet object, with its row count and column types."""

    size_bytes: int
    row_count: int
    schema: list[dict[str, str]]


@dataclass(frozen=True)
class StoredFileTable:
    """A file's saved table, its leading rows, and what was missing from it.

    `errors` lists the accounts of a saved result that failed, and
    `uncalculated_count` the workbook formulas that have no saved value.
    """

    parquet: StoredParquet
    sample_rows: list[dict[str, Any]]
    errors: list[dict[str, Any]]
    uncalculated_count: int


async def load_rows(
    ndjson: bytes, *, workspace_id: UUID, destination: StorageObjectRef
) -> StoredParquet:
    """Saves newline-delimited JSON rows as a Parquet object at `destination`."""
    if settings.COMPUTE_URL:
        table = await _load_in_service("ingest_rows", {}, [ndjson], workspace_id, destination)
        return table.parquet
    return await _store(await get_dataset_worker_pool().ingest_rows(ndjson), destination)


async def load_file(
    source: StoredInput,
    *,
    workspace_id: UUID,
    destination: StorageObjectRef,
    file_format: str,
    args: dict[str, Any],
) -> StoredFileTable:
    """Saves a stored CSV, TSV, workbook, or JSON file as a Parquet object at `destination`."""
    _require_own_inputs(workspace_id, [source])
    if settings.COMPUTE_URL:
        # The service refuses an empty download, and the worker explains an empty file.
        payload = [source if source.size_bytes else b""]
        return await _load_in_service(
            "ingest_file", {"format": file_format, **args}, payload, workspace_id, destination
        )
    data = await get_storage_provider().get_object(source.ref)
    ingested = await get_dataset_worker_pool().ingest_file(data, file_format=file_format, args=args)
    return StoredFileTable(
        await _store(ingested.parquet, destination),
        ingested.sample_rows,
        ingested.errors,
        ingested.uncalculated_count,
    )


async def run_query(
    sql: str,
    *,
    workspace_id: UUID,
    datasets: Sequence[tuple[str, StoredInput]],
    params: list[Any] | dict[str, Any] | None,
    max_rows: int,
    max_bytes: int,
) -> QueryRows:
    """Runs one read-only query over stored Parquet tables, each with its alias."""
    _require_own_inputs(workspace_id, [table for _, table in datasets])
    if settings.COMPUTE_URL:
        args = {
            "sql": sql,
            "params": params,
            "datasets": [{"alias": alias, "size": table.size_bytes} for alias, table in datasets],
            "max_rows": max_rows,
            "max_bytes": max_bytes,
        }
        answer = await _call_service(
            "query", args, [table for _, table in datasets], workspace_id=workspace_id
        )
        return _checked(QueryRows, answer.value)
    provider = get_storage_provider()
    return await get_dataset_worker_pool().query(
        sql,
        datasets=[(alias, await provider.get_object(table.ref)) for alias, table in datasets],
        params=params,
        max_rows=max_rows,
        max_bytes=max_bytes,
    )


def _require_own_inputs(workspace_id: UUID, inputs: Sequence[StoredInput]) -> None:
    """Applies the service's workspace rule when the work runs in this process too."""
    try:
        require_workspace_objects(workspace_id, inputs)
    except ComputeError as exc:
        raise _dataset_error(exc) from exc


async def _store(parquet: DatasetParquet, destination: StorageObjectRef) -> StoredParquet:
    await put_new_object_with_cleanup(
        get_storage_provider(), destination, parquet.data, content_type=_PARQUET_CONTENT_TYPE
    )
    return StoredParquet(len(parquet.data), parquet.row_count, parquet.schema)


async def _load_in_service(
    operation: str,
    args: dict[str, Any],
    payload: Sequence[bytes | StoredInput],
    workspace_id: UUID,
    destination: StorageObjectRef,
) -> StoredFileTable:
    output = UploadTarget(
        destination, _PARQUET_CONTENT_TYPE, settings.AGENT_DATASET_MAX_CONVERSATION_BYTES
    )
    loaded = await _call_service(operation, args, payload, workspace_id=workspace_id, output=output)
    # Rows a script saves have none of the fields that describe a file.
    described = {"sample_rows": [], "errors": [], "uncalculated_count": 0} | loaded.value
    parquet = loaded.value | {"size_bytes": loaded.output_size_bytes}
    try:
        return _checked(StoredFileTable, described | {"parquet": parquet})
    except DatasetWorkerError:
        await discard_object(get_storage_provider(), destination)
        raise


async def _call_service(
    operation: str,
    args: dict[str, Any],
    payload: Sequence[bytes | StoredInput],
    *,
    workspace_id: UUID,
    output: UploadTarget | None = None,
) -> ComputeResult:
    try:
        return await run_compute_operation(
            f"dataset.{operation}",
            workspace_id=workspace_id,
            args=args,
            payload=payload,
            output=output,
            timeout_seconds=settings.AGENT_DATASET_TIMEOUT_SECONDS,
        )
    except ComputeError as exc:
        if output is not None and exc.code == "output_too_large":
            raise dataset_storage_limit_error() from exc
        raise _dataset_error(exc) from exc


def dataset_storage_limit_error() -> AppValidationError:
    """Returns the refusal for a table that doesn't fit the conversation's dataset storage."""
    limit_mib = settings.AGENT_DATASET_MAX_CONVERSATION_BYTES // (1024 * 1024)
    return AppValidationError(
        f"This conversation reached its dataset storage limit of {limit_mib} MiB. Narrow the "
        "report, or start a new conversation."
    )


def _dataset_error(exc: ComputeError) -> AppValidationError:
    """Returns the error a worker in this process would raise for the same failure."""
    match exc.code:
        case "request":
            return DatasetQueryError(exc.message)
        case "timeout":
            return DatasetWorkerTimeoutError(
                "The dataset work stopped because it passed the time limit."
            )
        case "resource_limit" | "input_too_large" | "output_too_large":
            return DatasetWorkerLimitError(
                "The dataset work passed its memory limit. Use fewer rows or columns."
            )
        case "busy":
            return DatasetWorkerBusyError("Dataset processing is busy. Try again shortly.")
        case "unavailable":
            return DatasetWorkerError(
                "Dataset processing isn't available right now. Try again shortly."
            )
    return DatasetWorkerError("The dataset work couldn't be completed.")


def _checked[T](model: type[T], value: dict[str, Any]) -> T:
    """Reads a result that a process handling untrusted content wrote."""
    try:
        return TypeAdapter(model).validate_python(value)
    except ValidationError as exc:
        raise DatasetWorkerError("The dataset work gave an invalid result.") from exc
