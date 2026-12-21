# apps/api/services/documents/worker_process.py

"""Entry point for one document worker process.

The pool starts this module with a minimal environment. It must not import
application settings, database, or storage modules. Requests and responses are
the frames `utils.worker_frames` defines.
"""

import importlib
import json
import os
import resource
import sys
from typing import Any

from services.documents.precheck import PackageLimits, PackageRejectedError
from services.documents.reading import DocumentRequestError, OcrRequiredError
from utils.worker_frames import MEMORY_EXIT_CODE, read_frame, set_cpu_budget, write_frame


def apply_limits(memory_bytes: int, cpu_seconds: int) -> None:
    """Sets address-space and CPU limits before any Office library loads."""
    set_cpu_budget(cpu_seconds)
    try:
        resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
    except (ValueError, OSError):
        # macOS doesn't support RLIMIT_AS; the pool's timeout still applies locally.
        if sys.platform != "darwin":
            raise


def main() -> None:
    config = json.loads(sys.argv[1])
    apply_limits(config["memory_bytes"], config["cpu_seconds"])
    handlers = importlib.import_module(config["handlers"]).HANDLERS
    from services.documents.packages import require_safe_parsers

    require_safe_parsers()
    limits = PackageLimits(**config["limits"])
    requests, responses = sys.stdin.buffer, sys.stdout.buffer
    # Keep stray library output off the protocol stream.
    sys.stdout = sys.stderr
    while (request := read_frame(requests)) is not None:
        set_cpu_budget(config["cpu_seconds"])
        write_frame(responses, *_handle(handlers, limits, *request))


def _handle(
    handlers: dict[str, Any], limits: PackageLimits, header: dict[str, Any], payload: bytes
) -> tuple[dict[str, Any], bytes]:
    handler = handlers.get(header["operation"])
    if handler is None:
        return {"ok": False, "error": "invalid"}, b""
    try:
        result, data = handler(header["format"], header["args"], payload, limits)
    except PackageRejectedError as exc:
        return {"ok": False, "error": "rejected", "message": str(exc)}, b""
    except DocumentRequestError as exc:
        return {"ok": False, "error": "request", "message": str(exc)}, b""
    except OcrRequiredError:
        return {"ok": False, "error": "ocr_required"}, b""
    except MemoryError:
        # Heap state is unreliable after a failed allocation, so the worker exits.
        os._exit(MEMORY_EXIT_CODE)
    except Exception:
        return {"ok": False, "error": "unreadable"}, b""
    return {"ok": True, "result": result}, data or b""


if __name__ == "__main__":
    main()
