# apps/api/services/datasets/worker_process.py

"""Entry point for one dataset worker process.

The pool starts this module with a minimal environment. It must not import
application settings, database, or storage modules. Requests and responses are
the frames `utils.worker_frames` defines.
"""

import errno
import json
import math
import os
import re
import shutil
import sys
import tempfile
import traceback
from collections.abc import Iterable, Iterator, Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

from core.exceptions.general import AppValidationError
from services.datasets.rows import MAX_SAMPLE_ROWS, extract_dataset_rows, sample_dataset_rows
from services.documents.packages import open_archive, open_workbook_view, require_safe_parsers
from services.documents.precheck import PackageLimits, PackageRejectedError
from services.documents.reading import DocumentRequestError
from services.documents.tables import delimited_records, parse_json
from services.documents.xlsx_model import sheet_records
from utils.worker_frames import (
    MEMORY_EXIT_CODE,
    read_frame,
    set_address_space_limit,
    set_cpu_budget,
    write_frame,
)

_READ_ONLY_KEYWORDS = frozenset({"SELECT", "WITH", "DESCRIBE", "SUMMARIZE"})
_READ_ONLY_MESSAGE = "Only one read-only SELECT, WITH, DESCRIBE, or SUMMARIZE query is allowed."
_ALIAS = re.compile(r"[a-z_][a-z0-9_]{0,63}")
_LEADING_COMMENTS = re.compile(r"(?:\s+|--[^\n]*|/\*.*?\*/)*", re.DOTALL)
_LEADING_WORD = re.compile(r"[A-Za-z_]+")
# Every key stays a column however many there are, and only ISO dates become dates,
# because DuckDB would guess whether 03-04-2026 is in March or April.
_READ_ROWS = (
    "SELECT * FROM read_json(?, format='newline_delimited', sample_size=-1, "
    "map_inference_threshold=-1, field_appearance_threshold=0, "
    "dateformat='%Y-%m-%d', timestampformat='%Y-%m-%dT%H:%M:%S')"
)
_DIRECTORY_PREFIX = "praxis-dataset-"
_ZONED_TIMESTAMP = "TIMESTAMP WITH TIME ZONE"
_DELIMITERS = {"csv": ",", "tsv": "\t"}


def main() -> None:
    config = json.loads(sys.argv[1])
    set_cpu_budget(config["cpu_seconds"])
    set_address_space_limit(config["memory_bytes"])
    _delete_abandoned_directories()
    requests, responses = sys.stdin.buffer, sys.stdout.buffer
    # Keep stray library output off the protocol stream.
    sys.stdout = sys.stderr
    while (request := read_frame(requests)) is not None:
        set_cpu_budget(config["cpu_seconds"])
        write_frame(responses, *handle(config, *request))


def handle(
    config: dict[str, Any], header: dict[str, Any], payload: bytes | Sequence[Path]
) -> tuple[dict[str, Any], bytes]:
    """Runs one request and returns its response header and bytes.

    The compute service's child calls this too, so it must not depend on the frame loop.
    For a query, the child can pass the Parquet files themselves in place of their bytes.
    """
    handler = _HANDLERS.get(header["operation"])
    if handler is None:
        return {"ok": False, "error": "invalid"}, b""
    try:
        result, data = handler(header["args"], payload, config)
    except duckdb.OutOfMemoryException:
        return {"ok": False, "error": "limit"}, b""
    except (AppValidationError, DocumentRequestError, PackageRejectedError, duckdb.Error) as exc:
        return {"ok": False, "error": "request", "message": str(exc)}, b""
    except MemoryError:
        # Heap state is unreliable after a failed allocation, so the worker exits.
        os._exit(MEMORY_EXIT_CODE)
    except Exception as exc:
        # The compute service limits file size, and rows can be far larger than their CSV.
        if isinstance(exc, OSError) and exc.errno == errno.EFBIG:
            return {"ok": False, "error": "limit"}, b""
        # The message can hold dataset content, so only the type and place are logged.
        sys.stderr.write(f"Dataset worker failed: {type(exc).__name__}\n")
        traceback.print_tb(exc.__traceback__)
        return {"ok": False, "error": "failed"}, b""
    return {"ok": True, "result": result}, data


def _working_directory() -> tempfile.TemporaryDirectory[str]:
    return tempfile.TemporaryDirectory(prefix=f"{_DIRECTORY_PREFIX}{os.getpid()}-")


def _delete_abandoned_directories() -> None:
    """Deletes the files of workers that were killed in the middle of a call."""
    for directory in Path(tempfile.gettempdir()).glob(f"{_DIRECTORY_PREFIX}*"):
        owner = directory.name.removeprefix(_DIRECTORY_PREFIX).partition("-")[0]
        try:
            os.kill(int(owner), 0)
        except ProcessLookupError:
            shutil.rmtree(directory, ignore_errors=True)
        except (PermissionError, ValueError):
            continue


def _ingest_rows(
    _args: dict[str, Any], payload: bytes, config: dict[str, Any]
) -> tuple[dict[str, Any], bytes]:
    with _working_directory() as directory:
        rows_path = Path(directory) / "rows.ndjson"
        rows_path.write_bytes(payload)
        return _to_parquet(rows_path, config)


def _ingest_file(
    args: dict[str, Any], payload: bytes, config: dict[str, Any]
) -> tuple[dict[str, Any], bytes]:
    records, errors = _file_records(args, payload, PackageLimits(**config["limits"]))
    sample: list[dict[str, Any]] = []
    uncalculated_count = 0
    with _working_directory() as directory:
        rows_path = Path(directory) / "rows.ndjson"
        with rows_path.open("w", encoding="utf-8") as lines:
            for record, uncalculated in records:
                uncalculated_count += uncalculated
                row = _json_value(record)
                if len(sample) < MAX_SAMPLE_ROWS:
                    sample.append(row)
                lines.write(json.dumps(row, allow_nan=False) + "\n")
        if not sample:
            raise AppValidationError("The file has no data rows to load.")
        result, parquet = _to_parquet(rows_path, config)
    result |= {
        "sample_rows": sample_dataset_rows(sample),
        "errors": errors,
        "uncalculated_count": uncalculated_count,
    }
    return result, parquet


def _file_records(
    args: dict[str, Any], data: bytes, limits: PackageLimits
) -> tuple[Iterable[tuple[dict[str, Any], int]], list[dict[str, Any]]]:
    """Returns the records of a table file and the accounts of a saved result that failed.

    Each record comes with its number of formulas that have no saved value.
    """
    file_format = args["format"]
    if args.get("header_row") is not None and file_format != "xlsx":
        raise AppValidationError("header_row works only for .xlsx sheets. Omit it.")
    if file_format in _DELIMITERS:
        rows = delimited_records(data, delimiter=_DELIMITERS[file_format])
        return ((row, 0) for row in rows), []
    if file_format == "json":
        # A file is untrusted as a whole, so the sources its nodes name are ignored.
        extracted = extract_dataset_rows(parse_json(data), list_name=args.get("list_name"))
        return ((row, 0) for row in extracted.rows), extracted.errors
    return _sheet_records(args, data, limits), []


def _sheet_records(
    args: dict[str, Any], data: bytes, limits: PackageLimits
) -> Iterator[tuple[dict[str, Any], int]]:
    require_safe_parsers()
    open_archive(data, limits).close()
    formulas = open_workbook_view(data, data_only=False)
    values = open_workbook_view(data, data_only=True)
    try:
        yield from sheet_records(formulas, values, args)
    finally:
        formulas.close()
        values.close()


def _to_parquet(rows_path: Path, config: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
    """Converts newline-delimited JSON rows to Parquet, inferring types from every row.

    DuckDB gives a column that mixes types, such as numbers and "N/A", the JSON
    type, where text keeps its quotes. Those columns become plain text.
    """
    parquet_path = rows_path.with_suffix(".parquet")
    connection = _connect(config)
    try:
        connection.execute(f"CREATE TABLE dataset AS {_READ_ROWS}", [str(rows_path)])
        described = connection.execute("DESCRIBE dataset").fetchall()
        (row_count,) = connection.execute("SELECT count(*) FROM dataset").fetchall()[0]
        mixed = ", ".join(
            f"{name} ->> '$' AS {name}"
            for name in (_quoted(column) for column, kind, *_ in described if kind == "JSON")
        )
        rows = f"SELECT * REPLACE ({mixed}) FROM dataset" if mixed else "FROM dataset"  # noqa: S608
        connection.execute(
            f"COPY ({rows}) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)", [str(parquet_path)]
        )
    finally:
        connection.close()
    schema = [
        {"name": name, "type": "VARCHAR" if kind == "JSON" else kind}
        for name, kind, *_ in described
    ]
    return {"row_count": row_count, "schema": schema}, parquet_path.read_bytes()


def _query(
    args: dict[str, Any], payload: bytes | Sequence[Path], config: dict[str, Any]
) -> tuple[dict[str, Any], bytes]:
    with _working_directory() as directory:
        paths = (
            _write_datasets(args["datasets"], payload, Path(directory))
            if isinstance(payload, bytes)
            else payload
        )
        connection = _connect(config)
        try:
            _require_read_only(connection, args["sql"])
            _expose_datasets(connection, args["datasets"], paths)
            cursor = connection.execute(args["sql"], args["params"])
            described = cursor.description or ()
            columns = _unique_names(column[0] for column in described)
            if zoned := [column[0] for column in described if str(column[1]) == _ZONED_TIMESTAMP]:
                raise AppValidationError(
                    f"Cast {', '.join(zoned)} to TIMESTAMP. A result can't hold a time zone."
                )
            fetched = cursor.fetchmany(args["max_rows"] + 1)
        finally:
            connection.close()
    rows: list[dict[str, Any]] = []
    used = len(json.dumps(columns))
    for values in fetched[: args["max_rows"]]:
        row = dict(zip(columns, map(_json_value, values), strict=True))
        used += len(json.dumps(row, allow_nan=False)) + 1
        if used > args["max_bytes"]:
            break
        rows.append(row)
    if fetched and not rows:
        raise AppValidationError(
            "One result row is larger than a query may return. Select fewer columns or "
            "aggregate the data."
        )
    return {"columns": columns, "rows": rows, "truncated": len(rows) < len(fetched)}, b""


def _connect(config: dict[str, Any]) -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect(":memory:")
    connection.execute(f"SET memory_limit = '{int(config['memory_max_mb'])}MiB'")
    connection.execute(f"SET threads = {int(config['threads'])}")
    connection.execute("SET max_temp_directory_size = '0B'")
    connection.execute("SET autoinstall_known_extensions = false")
    connection.execute("SET autoload_known_extensions = false")
    return connection


def _quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _require_read_only(connection: duckdb.DuckDBPyConnection, sql: str) -> None:
    """Refuses SQL that isn't one read-only statement."""
    # The parser also calls PRAGMA a SELECT statement, so the first keyword is checked too.
    keyword = _LEADING_WORD.match(sql, _LEADING_COMMENTS.match(sql).end())
    if keyword is None or keyword.group().upper() not in _READ_ONLY_KEYWORDS:
        raise AppValidationError(_READ_ONLY_MESSAGE)
    statements = connection.extract_statements(sql)
    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
        raise AppValidationError(_READ_ONLY_MESSAGE)


def _write_datasets(datasets: list[dict[str, Any]], payload: bytes, directory: Path) -> list[Path]:
    """Writes each dataset's part of the payload to its own file."""
    blobs = memoryview(payload)
    offset = 0
    paths = []
    for index, dataset in enumerate(datasets):
        path = directory / f"{index}.parquet"
        path.write_bytes(blobs[offset : offset + dataset["size"]])
        offset += dataset["size"]
        paths.append(path)
    return paths


def _expose_datasets(
    connection: duckdb.DuckDBPyConnection,
    datasets: list[dict[str, Any]],
    parquet_paths: Sequence[Path],
) -> None:
    """Makes each Parquet file a view named by its dataset's alias, then locks access.

    DuckDB reads the files as the query runs, so memory follows what the query
    uses and not the size of its datasets. Once locked, the caller's SQL can read
    these files and nothing else, and can't change a setting.
    """
    paths: dict[str, str] = {}
    for dataset, parquet_path in zip(datasets, parquet_paths, strict=True):
        alias = dataset["alias"]
        if not _ALIAS.fullmatch(alias):
            raise AppValidationError(f"{alias!r} isn't a valid dataset alias.")
        paths[alias] = "'" + str(parquet_path).replace("'", "''") + "'"
    connection.execute(f"SET allowed_paths = [{', '.join(paths.values())}]")
    connection.execute("SET enable_external_access = false")
    for alias, path in paths.items():
        view = f"CREATE VIEW {_quoted(alias)} AS SELECT * FROM read_parquet({path})"  # noqa: S608
        connection.execute(view)
    connection.execute("SET lock_configuration = true")


def _unique_names(names: Iterable[str]) -> list[str]:
    """Returns result column names, numbering repeats such as the two `id` columns of a join."""
    unique: list[str] = []
    for name in names:
        candidate, suffix = name, 2
        while candidate in unique:
            candidate, suffix = f"{name}_{suffix}", suffix + 1
        unique.append(candidate)
    return unique


def _json_value(value: Any) -> Any:
    """Returns a DuckDB or workbook value as JSON, refusing numbers that JSON can't carry."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, (float, Decimal)):
        number = float(value)
        if not math.isfinite(number):
            raise AppValidationError(
                "The result holds NaN or Infinity, which JSON can't carry. Filter those "
                "values or replace them with NULLIF."
            )
        return int(value) if isinstance(value, Decimal) and value == value.to_integral() else number
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return value.total_seconds()
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return str(value)


_HANDLERS = {
    "ingest_rows": _ingest_rows,
    "ingest_file": _ingest_file,
    "query": _query,
}

if __name__ == "__main__":
    main()
