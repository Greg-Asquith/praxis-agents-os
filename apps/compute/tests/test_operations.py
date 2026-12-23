# apps/compute/tests/test_operations.py

"""The service's operations against the worker code they wrap, and what limits them."""

import base64
import io
import json
import os
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from driver.server import DriverConfig, OperationError, handle_request
from driver_testing.plugin import FakeStorage
from openpyxl import Workbook, load_workbook

from compute import operations as compute_operations
from compute.operations import build_operations
from compute.self_check import check_workers
from compute.worker_config import MIB, WorkerConfig
from services.datasets import worker_process as dataset_worker
from services.documents import worker_process as document_worker
from services.documents.handlers import HANDLERS
from services.documents.precheck import PackageLimits

WORKER_CONFIG = WorkerConfig()
OPERATIONS = build_operations(WORKER_CONFIG)
ROWS = [{"campaign": f"c{index % 3}", "cost": index * 1.5} for index in range(100)]
TOTALS_SQL = "SELECT campaign, sum(cost) AS cost FROM report GROUP BY 1 ORDER BY 1"


def test_every_worker_operation_is_offered() -> None:
    expected = {f"document.{name}" for name in HANDLERS}
    expected |= {f"dataset.{name}" for name in dataset_worker._HANDLERS}

    assert set(OPERATIONS) == expected


def test_a_document_read_matches_the_worker_code(config: DriverConfig) -> None:
    document = Document()
    document.add_heading("Quarterly report", level=1)
    document.add_paragraph("Revenue rose by 12%.")
    data = _saved(document)
    args = {"max_chars": 10_000, "source_ref": "file:report"}

    result = _call(config, "document.read", data, format="docx", args=args)

    header = {"operation": "read", "format": "docx", "args": args}
    limits = PackageLimits(**WORKER_CONFIG.for_child()["limits"])
    expected, _ = document_worker.handle(HANDLERS, limits, header, data)
    assert "Revenue rose by 12%." in json.dumps(result["value"])
    assert result == {"value": expected["result"], "data": None}


def test_an_edit_reads_and_writes_signed_urls(storage: FakeStorage, config: DriverConfig) -> None:
    workbook = Workbook()
    workbook.active["A1"] = "before"
    storage.objects["book.xlsx"] = _saved(workbook)
    args = {
        "operations": [
            {"op": "set_cells", "sheet": "Sheet", "anchor": "A1", "values": [["after"]]}
        ],
        "max_chars": 10_000,
        "source_ref": "file:book",
        "max_cells": 1_000,
    }

    response = _request(
        config,
        "document.edit",
        {"format": "xlsx", "args": args, "data": None},
        inputs=[storage.source("book.xlsx")],
        outputs=[storage.target("edited.xlsx")],
    )

    edited = storage.uploads["edited.xlsx"]
    assert load_workbook(io.BytesIO(edited)).active["A1"].value == "after"
    assert response["outputs"][0]["size_bytes"] == len(edited)
    assert response["result"]["data"] is None


def test_a_saved_dataset_can_be_queried_with_others(
    storage: FakeStorage, config: DriverConfig
) -> None:
    names = [f"table{index}" for index in range(12)]
    for name in names:
        rows = "\n".join(json.dumps(row) for row in ROWS).encode()
        _request(
            config,
            "dataset.ingest_rows",
            {"args": {}, "data": _encoded(rows)},
            outputs=[storage.target(name)],
        )
        storage.objects[name] = storage.uploads[name]

    datasets = [{"alias": name, "size": len(storage.objects[name])} for name in names]
    # More inputs than the driver's default of 10, and the last one is read.
    response = _request(
        config,
        "dataset.query",
        {"args": _query_args(TOTALS_SQL.replace("report", names[-1]), datasets), "data": None},
        inputs=[storage.source(name) for name in names],
    )

    assert response["result"]["value"]["rows"] == [
        {"campaign": "c0", "cost": 2524.5},
        {"campaign": "c1", "cost": 2425.5},
        {"campaign": "c2", "cost": 2475.0},
    ]


def test_a_refusal_keeps_the_workers_code_and_message(config: DriverConfig) -> None:
    with pytest.raises(OperationError) as unreadable:
        _call(config, "document.read", b"not a workbook", format="xlsx", args={"max_chars": 100})
    with pytest.raises(OperationError) as write:
        _call(config, "dataset.query", b"", args=_query_args("CREATE TABLE t (id INT)", []))

    assert (unreadable.value.code, unreadable.value.message) == (
        "rejected",
        "The file isn't a valid Office document.",
    )
    assert write.value.code == "request"
    assert "read-only" in write.value.message


def test_work_past_its_limits_fails_and_the_next_request_succeeds(
    storage: FakeStorage, config: DriverConfig
) -> None:
    endless = "SELECT count(*) AS n FROM range(10000000) a, range(10000000) b"
    with pytest.raises(OperationError) as slow:
        _call(config, "dataset.query", b"", timeout_seconds=3, args=_query_args(endless, []))
    # DuckDB passes its own memory limit, and a document child its address-space limit.
    large = "SELECT list(repeat('x', 1000) || i) AS v FROM range(5000000) t(i)"
    with pytest.raises(OperationError) as large_query:
        _call(config, "dataset.query", b"", args=_query_args(large, []))
    small_child = build_operations(WorkerConfig(document_memory_bytes=256 * MIB))
    rows = b"[" + b"{}," * 5_000_000 + b"{}]"
    with pytest.raises(OperationError) as large_document:
        _call(config, "document.read_table", rows, small_child, format="json", args={})

    # Each row repeats the column names, so the rows are far larger than the CSV.
    wide_csv = b",".join(b"column_with_a_long_name_%d" % i for i in range(20))
    wide_csv += (b"\n" + b",".join([b"1"] * 20)) * 5_000
    small_files = replace(config, max_output_bytes=MIB)
    with pytest.raises(OperationError) as large_file:
        _request(
            small_files,
            "dataset.ingest_file",
            {"args": {"format": "csv"}, "data": _encoded(wide_csv)},
            outputs=[storage.target("wide")],
        )

    assert slow.value.code == "timeout"
    assert large_query.value.code == "resource_limit"
    assert large_document.value.code == "resource_limit"
    assert large_file.value.code == "resource_limit"
    answer = _call(config, "dataset.query", b"", args=_query_args("SELECT 42 AS answer", []))
    assert answer["value"]["rows"] == [{"answer": 42}]


def test_start_up_fails_when_a_worker_cannot_run(config: DriverConfig) -> None:
    check_workers(config, OPERATIONS)

    # Too little memory to load the Office libraries.
    with pytest.raises(OperationError):
        check_workers(config, build_operations(WorkerConfig(document_memory_bytes=48 * MIB)))


def test_a_transfer_outside_the_storage_prefix_is_refused(
    storage: FakeStorage, config: DriverConfig
) -> None:
    source = {"url": "http://192.0.2.1/table.parquet", "headers": {}, "size_bytes": 10}
    datasets = [{"alias": "report", "size": 10}]

    with pytest.raises(OperationError) as error:
        _request(
            config,
            "dataset.query",
            {"args": _query_args(TOTALS_SQL, datasets), "data": None},
            inputs=[source],
        )

    assert error.value.code == "invalid_request"
    assert storage.requests == []


def test_the_driver_reads_only_regular_files_from_a_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = tmp_path / "secret"
    secret.write_text('{"ok": true, "result": {"leaked": true}}')
    link, pipe, large = tmp_path / "link", tmp_path / "pipe", tmp_path / "large"
    link.symlink_to(secret)
    os.mkfifo(pipe)
    large.write_bytes(b" " * 200)
    monkeypatch.setattr(compute_operations, "MAX_RESULT_JSON_BYTES", 100)

    codes = []
    for path in (link, pipe, large):
        with pytest.raises(OperationError) as error:
            compute_operations._read_response(path)
        codes.append(error.value.code)

    assert codes == ["failed", "failed", "output_too_large"]


def _query_args(sql: str, datasets: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "sql": sql,
        "params": None,
        "datasets": datasets,
        "max_rows": 10,
        "max_bytes": MIB,
    }


def _saved(document: Any) -> bytes:
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _encoded(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _call(
    config: DriverConfig,
    operation: str,
    data: bytes,
    operations: dict = OPERATIONS,
    *,
    timeout_seconds: int = 60,
    **arguments: Any,
) -> dict[str, Any]:
    """Runs an operation with its bytes inline and returns its result."""
    return _request(
        config,
        operation,
        {**arguments, "data": _encoded(data)},
        operations=operations,
        timeout_seconds=timeout_seconds,
    )["result"]


def _request(
    config: DriverConfig,
    operation: str,
    arguments: dict[str, Any],
    *,
    inputs: list[dict] | None = None,
    outputs: list[dict] | None = None,
    operations: dict = OPERATIONS,
    timeout_seconds: int = 60,
) -> dict[str, Any]:
    payload = {
        "operation": operation,
        "timeout_seconds": timeout_seconds,
        "inputs": inputs or [],
        "outputs": outputs or [],
        "arguments": arguments,
    }
    return handle_request(payload, config=config, operations=operations)
