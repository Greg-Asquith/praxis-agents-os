# apps/api/tests/support/compute.py

"""A stand-in for the compute service that runs the real worker code."""

import base64
import importlib
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from core.settings import settings
from services.compute.domain import ComputeError
from services.datasets.worker_process import handle as handle_dataset
from services.documents.handlers import HANDLERS
from services.documents.precheck import PackageLimits
from services.documents.worker_process import handle as handle_document
from services.storage.domain import StorageObjectRef, make_storage_object_ref
from services.storage.factory import get_storage_provider
from utils.isolated_service import IsolatedService

# The package exports a function with the module's name.
run_compute_operation_module = importlib.import_module("services.compute.run_compute_operation")

_WORKER_CONFIG = {
    "memory_max_mb": 256,
    "threads": 2,
    "limits": {
        "max_entries": 5_000,
        "max_uncompressed_bytes": 200 * 1024 * 1024,
        "max_compression_ratio": 100,
    },
}


class FakeComputeService:
    """Reads and writes only the objects a request signs, and keeps each request it got."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []

    async def post(
        self, _service: IsolatedService, payload: dict[str, Any], *, request_seconds: float
    ) -> dict[str, Any]:
        self.requests.append(payload)
        provider = get_storage_provider()
        arguments = payload["arguments"]
        data = b"".join(
            [await provider.get_object(signed_ref(item["url"])) for item in payload["inputs"]]
        )
        if arguments["data"] is not None:
            data = base64.b64decode(arguments["data"])
        worker, _, operation = payload["operation"].partition(".")
        header = {"operation": operation, "args": arguments["args"]}
        if worker == "dataset":
            response, written = handle_dataset(_WORKER_CONFIG, header, data)
        else:
            header["format"] = arguments["format"]
            limits = PackageLimits(**_WORKER_CONFIG["limits"])
            response, written = handle_document(HANDLERS, limits, header, data)
        if not response["ok"]:
            raise ComputeError(response["error"], response.get("message", ""))
        for target in payload["outputs"]:
            if len(written) > target["max_size_bytes"]:
                raise ComputeError("output_too_large", "The output is too large.")
            await provider.put_object(signed_ref(target["url"]), written, overwrite=False)
        inline = base64.b64encode(written).decode() if written and not payload["outputs"] else None
        return {
            "ok": True,
            "result": {"value": response["result"], "data": inline},
            "outputs": [{"size_bytes": len(written)} for _ in payload["outputs"]],
        }


def use_fake_compute_service(monkeypatch: pytest.MonkeyPatch) -> FakeComputeService:
    """Sends document and dataset work to a fake service, as a deployment with COMPUTE_URL does."""
    service = FakeComputeService()
    monkeypatch.setattr(settings, "COMPUTE_URL", "http://compute.test")
    monkeypatch.setattr(settings, "COMPUTE_AUTH", "none")
    monkeypatch.setattr(run_compute_operation_module, "post_isolated_operation", service.post)
    return service


def signed_ref(url: str) -> StorageObjectRef:
    """Returns the object a local signed URL reads or writes."""
    parts = urlsplit(url)
    _, _, target = parts.path.partition("/storage/")
    kind, _, key = target.partition("/")
    if kind == "upload":
        bucket, _, key = key.partition("/")
    else:
        bucket = parse_qs(parts.query)["bucket"][0]
    return make_storage_object_ref(bucket, unquote(key))
