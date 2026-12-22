# apps/compute/compute/operations.py

"""The operations the compute service offers: one for each worker operation in the API.

Runs in the driver, so it uses only the standard library. A child that parsed an
untrusted file wrote the results, so the driver checks them before it answers.
"""

import base64
import binascii
import json
import os
import stat
import sys
from functools import partial
from pathlib import Path
from typing import Any

from driver.child import ChildResult
from driver.server import Operation, OperationContext, OperationError

from compute.worker_config import MIB, WorkerConfig

CHILD_SCRIPT = Path(__file__).resolve().parent / "child.py"

DOCUMENT_OPERATIONS = (
    "read",
    "read_table",
    "extract_image",
    "edit",
    "to_markdown",
    "markdown_window",
    "find_markdown",
    "web_page",
    "page_facts",
    "inspect_web_page",
    "read_sitemap",
    "read_robots",
    "find_bundle_tags",
)
DATASET_OPERATIONS = ("ingest_rows", "ingest_file", "query")
DOCUMENT_FORMATS = frozenset({"pptx", "xlsx", "docx", "csv", "tsv", "json", "markdown"})
# These return a file, which always leaves by signed upload because its size isn't known first.
UPLOADED_RESULTS = frozenset({"document.edit", "dataset.ingest_rows", "dataset.ingest_file"})

# A query downloads each dataset it names, and an edit the document and its images.
MAX_INPUTS = 100
MAX_RESULT_JSON_BYTES = 16 * MIB
# The largest image a document read returns. Encoded, it fits Cloud Run's 32 MiB response.
MAX_INLINE_RESULT_BYTES = 20 * MIB
MAX_MESSAGE_CHARS = 500
# The worker code exits with this after a failed allocation; see utils/worker_frames.py.
MEMORY_EXIT_CODE = 70

WORKER_ERRORS = {
    "rejected": "The file was refused.",
    "request": "The request doesn't match the file or data.",
    "ocr_required": "The PDF has no text layer.",
    "unreadable": "The file couldn't be opened.",
}


def build_operations(config: WorkerConfig) -> dict[str, Operation]:
    """Returns every operation by its public name, such as `document.read`."""
    names = [("document", name) for name in DOCUMENT_OPERATIONS]
    names += [("dataset", name) for name in DATASET_OPERATIONS]
    return {
        f"{worker}.{name}": Operation(
            validate=partial(_validate, worker=worker),
            input_count=partial(_input_count, operation=f"{worker}.{name}"),
            output_count=partial(_output_count, operation=f"{worker}.{name}"),
            run=partial(_run, worker=worker, name=name, config=config),
            max_inputs=MAX_INPUTS,
        )
        for worker, name in names
    }


def _validate(arguments: dict[str, Any], *, worker: str) -> dict[str, Any]:
    """Checks the envelope and decodes inline bytes. The worker code checks its own `args`."""
    expected = {"args", "data"} | ({"format"} if worker == "document" else set())
    if set(arguments) != expected or not isinstance(arguments["args"], dict):
        raise _invalid("The arguments have the wrong fields.")
    if worker == "document" and (
        not isinstance(arguments["format"], str) or arguments["format"] not in DOCUMENT_FORMATS
    ):
        raise _invalid("The document format isn't supported.")
    data = arguments["data"]
    if data is None:
        return arguments
    if not isinstance(data, str):
        raise _invalid("data must be base64 text, or null when the bytes are signed inputs.")
    try:
        return {**arguments, "data": base64.b64decode(data, validate=True)}
    except (binascii.Error, ValueError) as exc:
        raise _invalid("data isn't valid base64.") from exc


def _input_count(arguments: dict[str, Any], *, operation: str) -> int:
    """Returns how many signed downloads make up the payload, in the order it holds them."""
    if arguments["data"] is not None:
        return 0
    if operation == "dataset.query":
        return _length(arguments["args"], "datasets")
    if operation == "document.edit":
        return 1 + _length(arguments["args"], "attachment_sizes")
    return 1


def _output_count(arguments: dict[str, Any], *, operation: str) -> int:
    return int(operation in UPLOADED_RESULTS)


def _length(args: dict[str, Any], key: str) -> int:
    parts = args.get(key, [])
    if not isinstance(parts, list):
        raise _invalid(f"{key} must be a list.")
    return len(parts)


def _run(
    context: OperationContext,
    arguments: dict[str, Any],
    *,
    worker: str,
    name: str,
    config: WorkerConfig,
) -> dict[str, Any]:
    result_path = context.workdir / "result.json"
    uploaded = context.output_count > 0
    data_path = context.output_path(0) if uploaded else context.workdir / "result.bin"
    request = {
        "worker": worker,
        "header": {
            "operation": name,
            "args": arguments["args"],
            **({"format": arguments["format"]} if worker == "document" else {}),
        },
        "config": config.for_child(),
        "payload_paths": [str(path) for path in _payload_paths(context, arguments["data"])],
        # DuckDB reads downloaded Parquet files directly, so a query holds one copy of its data.
        "read_in_place": (worker, name) == ("dataset", "query") and arguments["data"] is None,
        "result_path": str(result_path),
        "data_path": str(data_path),
    }
    request_path = context.workdir / "request.json"
    request_path.write_text(json.dumps(request))
    child = context.run(
        [sys.executable, "-I", str(CHILD_SCRIPT), str(request_path)],
        memory_bytes=config.document_memory_bytes if worker == "document" else None,
    )
    _require_finished(child)
    value = _read_response(result_path)
    data = None if uploaded else _read_file(data_path, max_bytes=MAX_INLINE_RESULT_BYTES)
    return {"value": value, "data": base64.b64encode(data).decode() if data else None}


def _payload_paths(context: OperationContext, data: bytes | None) -> list[Path]:
    if data is None:
        return [context.fetch_input(index) for index in range(len(context.inputs))]
    path = context.workdir / "payload.bin"
    path.write_bytes(data)
    return [path]


def _require_finished(child: ChildResult) -> None:
    if child.returncode == 0:
        return
    if (
        child.signal is not None
        or child.returncode == MEMORY_EXIT_CODE
        or "MemoryError" in child.stderr_tail
    ):
        raise _limit_reached()
    raise _failed()


def _read_response(path: Path) -> dict[str, Any]:
    """Returns the worker's result, or raises the error its response header names."""
    try:
        header = json.loads(_read_file(path, max_bytes=MAX_RESULT_JSON_BYTES))
    except (ValueError, RecursionError) as exc:
        raise _failed() from exc
    if not isinstance(header, dict):
        raise _failed()
    if header.get("ok") is True and isinstance(header.get("result"), dict):
        return header["result"]
    error = header.get("error")
    if error == "limit":
        raise _limit_reached()
    if not isinstance(error, str) or error not in WORKER_ERRORS:
        raise _failed()
    message = str(header.get("message") or WORKER_ERRORS[error])
    raise OperationError(error, message[:MAX_MESSAGE_CHARS])


def _read_file(path: Path, *, max_bytes: int) -> bytes:
    """Reads a file the child wrote, refusing links, pipes, and files over the limit."""
    try:
        # Without O_NONBLOCK, opening a named pipe would wait past the deadline.
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        raise _failed() from exc
    with os.fdopen(descriptor, "rb") as handle:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise _failed()
        data = handle.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise OperationError("output_too_large", "The result is too large.")
    return data


def _invalid(message: str) -> OperationError:
    return OperationError("invalid_request", message)


def _limit_reached() -> OperationError:
    return OperationError("resource_limit", "The work passed its memory or processing limit.")


def _failed() -> OperationError:
    return OperationError("failed", "The work couldn't be completed.")
