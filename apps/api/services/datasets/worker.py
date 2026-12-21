# apps/api/services/datasets/worker.py

"""Process-local pool of DuckDB dataset worker processes.

Parquet conversion and SQL run in the workers, so a slow or hostile query
can't block or read from the application process.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from core.exceptions.general import AppValidationError
from core.settings import settings
from services.documents.precheck import PackageLimits
from utils.worker_pool import WorkerPool

_MAX_RESULT_BYTES = 128 * 1024 * 1024
# DuckDB's memory limit leaves out long strings and Python's own objects, so the
# process needs a limit too. The largest load measured used 1.3 GiB of address space.
_ADDRESS_SPACE_BYTES = 2 * 1024 * 1024 * 1024
_MAX_ERROR_CHARS = 500


class DatasetQueryError(AppValidationError):
    """The SQL or the data was refused.

    The message can quote cells and column names, so `taint_sources` names the
    untrusted content they may come from.
    """

    def __init__(self, message: str, *, taint_sources: Sequence[dict[str, str]] = ()) -> None:
        super().__init__(message)
        self.taint_sources = list(taint_sources)


class DatasetWorkerError(AppValidationError):
    """The dataset worker stopped before it finished the call."""


class DatasetWorkerLimitError(DatasetWorkerError):
    """The dataset worker passed its time or memory limit."""


class DatasetWorkerTimeoutError(DatasetWorkerLimitError):
    """The dataset worker passed its wall-clock limit, which a busy host can cause."""


class DatasetWorkerBusyError(DatasetWorkerError):
    """Every dataset worker stayed in use for the whole wait."""


@dataclass(frozen=True)
class DatasetParquet:
    """A table as Parquet bytes, with its row count and column types."""

    data: bytes
    row_count: int
    schema: list[dict[str, str]]


@dataclass(frozen=True)
class IngestedFile:
    """A file's table, its leading rows, and what was missing from it.

    `errors` lists the accounts of a saved result that failed, and
    `uncalculated_count` the workbook formulas that have no saved value.
    """

    parquet: DatasetParquet
    sample_rows: list[dict[str, Any]]
    errors: list[dict[str, Any]]
    uncalculated_count: int


@dataclass(frozen=True)
class QueryRows:
    columns: list[str]
    rows: list[dict[str, Any]]
    truncated: bool


class DatasetWorkerPool(WorkerPool):
    """Own the dataset worker processes for one application process."""

    module = "services.datasets.worker_process"
    subject = "dataset"
    limit_message = "The dataset work stopped because it passed the time or memory limit."
    error = DatasetWorkerError
    limit_error = DatasetWorkerLimitError
    timeout_error = DatasetWorkerTimeoutError
    busy_error = DatasetWorkerBusyError

    def __init__(
        self,
        *,
        workers: int,
        timeout_seconds: float,
        memory_max_mb: int,
        threads: int,
        limits: PackageLimits,
    ) -> None:
        super().__init__(
            workers=workers,
            timeout_seconds=timeout_seconds,
            max_result_bytes=_MAX_RESULT_BYTES,
            config={
                "memory_max_mb": memory_max_mb,
                "threads": threads,
                # CPU time adds up across threads, so the budget scales with them.
                "cpu_seconds": math.ceil(timeout_seconds * threads) + 2,
                "memory_bytes": _ADDRESS_SPACE_BYTES,
                "limits": asdict(limits),
            },
        )

    @classmethod
    def from_settings(cls) -> DatasetWorkerPool:
        return cls(
            workers=settings.AGENT_DATASET_POOL_SIZE,
            timeout_seconds=settings.AGENT_DATASET_TIMEOUT_SECONDS,
            memory_max_mb=settings.AGENT_DATASET_MEMORY_MAX_MB,
            threads=settings.AGENT_DATASET_THREADS,
            limits=PackageLimits(
                max_entries=settings.DOCUMENT_TOOLS_MAX_ZIP_ENTRIES,
                max_uncompressed_bytes=settings.DOCUMENT_TOOLS_MAX_UNCOMPRESSED_BYTES,
                max_compression_ratio=settings.DOCUMENT_TOOLS_MAX_COMPRESSION_RATIO,
            ),
        )

    async def ingest_rows(self, ndjson: bytes) -> DatasetParquet:
        """Converts newline-delimited JSON rows to Parquet."""
        result, data = await self._run("ingest_rows", {}, ndjson)
        return DatasetParquet(data, result["row_count"], result["schema"])

    async def ingest_file(
        self, data: bytes, *, file_format: str, args: dict[str, Any]
    ) -> IngestedFile:
        """Converts a CSV, TSV, workbook, or JSON file to Parquet.

        `args` may hold `sheet`, `range`, and `header_row` for a workbook, and
        `list_name` for JSON.
        """
        result, parquet = await self._run("ingest_file", {"format": file_format, **args}, data)
        return IngestedFile(
            DatasetParquet(parquet, result["row_count"], result["schema"]),
            result["sample_rows"],
            result["errors"],
            result["uncalculated_count"],
        )

    async def query(
        self,
        sql: str,
        *,
        datasets: Sequence[tuple[str, bytes]],
        params: list[Any] | dict[str, Any] | None = None,
        max_rows: int,
        max_bytes: int,
    ) -> QueryRows:
        """Runs one read-only query over the given tables, each an alias and its Parquet bytes."""
        args = {
            "sql": sql,
            "params": params,
            "datasets": [{"alias": alias, "size": len(blob)} for alias, blob in datasets],
            "max_rows": max_rows,
            "max_bytes": max_bytes,
        }
        result, _ = await self._run("query", args, *(blob for _, blob in datasets))
        return QueryRows(result["columns"], result["rows"], result["truncated"])

    async def _run(
        self, operation: str, args: dict[str, Any], *payload: bytes
    ) -> tuple[dict[str, Any], bytes]:
        response, data = await self.call({"operation": operation, "args": args}, *payload)
        if response.get("ok") is True:
            return response["result"], data
        if response.get("error") == "request":
            raise DatasetQueryError(str(response.get("message", ""))[:_MAX_ERROR_CHARS])
        if response.get("error") == "limit":
            raise DatasetWorkerLimitError(
                "The dataset work passed its memory limit. Use fewer rows or columns."
            )
        raise DatasetWorkerError("The dataset worker couldn't run the requested operation.")


_default_pool: DatasetWorkerPool | None = None


def get_dataset_worker_pool() -> DatasetWorkerPool:
    """Return the process-wide pool, creating it on first use."""
    global _default_pool
    if _default_pool is None:
        _default_pool = DatasetWorkerPool.from_settings()
    return _default_pool


async def close_dataset_worker_pool() -> None:
    """Close and discard the process-wide pool."""
    global _default_pool
    pool, _default_pool = _default_pool, None
    if pool is not None:
        await pool.close()
