# apps/compute/compute/self_check.py

"""Start-up check: one tiny workbook read and one tiny query, each in an isolated child.

It proves the Office libraries and DuckDB run under the seccomp filter and limits
before the service accepts a request.
"""

import base64
from pathlib import Path
from typing import Any

from driver.server import DriverConfig, Operation, handle_request

# The image build writes both files.
READY_FILES = Path(__file__).resolve().parent.parent / "ready"
TIMEOUT_SECONDS = 60


def check_workers(config: DriverConfig, operations: dict[str, Operation]) -> None:
    """Raises unless both workers answer through their real operations."""
    workbook = (READY_FILES / "workbook.xlsx").read_bytes()
    table = (READY_FILES / "table.parquet").read_bytes()

    def run(operation: str, data: bytes, **arguments: Any) -> dict[str, Any]:
        request = {
            "operation": operation,
            "timeout_seconds": min(TIMEOUT_SECONDS, config.max_timeout_seconds),
            "inputs": [],
            "outputs": [],
            "arguments": {**arguments, "data": base64.b64encode(data).decode()},
        }
        return handle_request(request, config=config, operations=operations)["result"]["value"]

    run("document.read", workbook, format="xlsx", args={"max_chars": 1_000, "source_ref": "ready"})
    answer = run(
        "dataset.query",
        table,
        args={
            "sql": "SELECT answer FROM ready",
            "params": None,
            "datasets": [{"alias": "ready", "size": len(table)}],
            "max_rows": 1,
            "max_bytes": 1_000,
        },
    )
    if answer["rows"] != [{"answer": 42}]:
        raise RuntimeError("The dataset check returned the wrong rows")
