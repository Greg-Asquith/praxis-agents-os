# apps/api/services/compute/run_compute_operation.py

"""Runs one worker operation on the isolated compute service."""

import asyncio
import base64
import logging
import math
from collections.abc import Sequence
from datetime import timedelta
from typing import Any
from uuid import UUID

from core.settings import settings
from services.compute.domain import (
    MAX_INLINE_BYTES,
    ComputeError,
    ComputeResult,
    StoredInput,
    UploadTarget,
)
from services.media.utils import stage_media_input
from services.storage.domain import StorageBucket
from services.storage.factory import get_storage_provider
from services.storage.utils import discard_object, service_transfer_url
from services.storage.workspace_buckets import workspace_id_for_ref
from utils.isolated_service import IsolatedService, post_isolated_operation

logger = logging.getLogger(__name__)

# Signed URLs outlive the request by this much, which covers clock differences.
_URL_ALLOWANCE_SECONDS = 60


async def run_compute_operation(
    operation: str,
    *,
    workspace_id: UUID,
    args: dict[str, Any],
    payload: bytes | Sequence[StoredInput],
    output: UploadTarget | None = None,
    timeout_seconds: float,
) -> ComputeResult:
    """Runs an operation such as `dataset.query`, and returns its result once its file is stored.

    The caller must have authorised every stored input for `workspace_id`. Bytes over the
    inline limit travel through staging. The service gets one signed GET per input and one
    signed PUT for `output`, which is create-only; a failed call leaves no object there.
    """
    if isinstance(payload, bytes) and len(payload) > MAX_INLINE_BYTES:
        # The staging lifecycle rule removes what a stopped process leaves behind.
        staged = await stage_media_input(workspace_id, payload, extension=".bin")
        try:
            return await run_compute_operation(
                operation,
                workspace_id=workspace_id,
                args=args,
                payload=[StoredInput(staged, len(payload))],
                output=output,
                timeout_seconds=timeout_seconds,
            )
        finally:
            await discard_object(get_storage_provider(), staged)

    inputs = [] if isinstance(payload, bytes) else payload
    _require_workspace_objects(workspace_id, inputs, output)
    # An instance may have to start first, so waiting for one gets as long as the work.
    service_seconds = math.ceil(timeout_seconds)
    request_seconds = service_seconds * 2
    expires_in = timedelta(seconds=request_seconds + _URL_ALLOWANCE_SECONDS)
    request = {
        "operation": operation,
        "timeout_seconds": service_seconds,
        "inputs": await asyncio.gather(*(_signed_input(item, expires_in) for item in inputs)),
        "outputs": [await _signed_output(output, expires_in)] if output else [],
        "arguments": {
            "args": args,
            "data": base64.b64encode(payload).decode() if isinstance(payload, bytes) else None,
        },
    }
    try:
        body = await post_isolated_operation(_service(), request, request_seconds=request_seconds)
        return ComputeResult(_result_value(body), await _stored_size(output) if output else 0)
    except BaseException as exc:
        if output is not None:
            await discard_object(get_storage_provider(), output.ref)
        if isinstance(exc, ComputeError):
            # The message can quote a person's data, so only the code is logged.
            logger.info(
                "Compute operation failed", extra={"operation": operation, "code": exc.code}
            )
        raise


def _service() -> IsolatedService:
    return IsolatedService(
        label="compute service",
        url=str(settings.COMPUTE_URL),
        auth=settings.COMPUTE_AUTH,
        shared_secret=settings.COMPUTE_SHARED_SECRET,
        error=ComputeError,
    )


def _require_workspace_objects(
    workspace_id: UUID, inputs: Sequence[StoredInput], output: UploadTarget | None
) -> None:
    """Refuses to sign another workspace's object, or a write outside this workspace."""
    readable = all(
        item.ref.bucket == StorageBucket.PLATFORM_PRIVATE
        or workspace_id_for_ref(item.ref) == workspace_id
        for item in inputs
    )
    if not readable or (output and workspace_id_for_ref(output.ref) != workspace_id):
        raise ComputeError("forbidden", "The file isn't in this workspace.")


async def _signed_input(item: StoredInput, expires_in: timedelta) -> dict[str, Any]:
    signed = await get_storage_provider().create_signed_download(item.ref, expires_in=expires_in)
    return {
        "url": service_transfer_url(signed.url),
        "headers": signed.headers,
        "size_bytes": item.size_bytes,
    }


async def _signed_output(output: UploadTarget, expires_in: timedelta) -> dict[str, Any]:
    signed = await get_storage_provider().create_signed_bounded_upload(
        output.ref,
        content_type=output.content_type,
        max_size_bytes=output.max_size_bytes,
        expires_in=expires_in,
    )
    return {"url": service_transfer_url(signed.url), "headers": signed.headers}


def _result_value(body: dict[str, Any]) -> dict[str, Any]:
    result = body.get("result")
    value = result.get("value") if isinstance(result, dict) else None
    if not isinstance(value, dict):
        raise ComputeError("invalid_response", "The compute service gave an invalid answer.")
    return value


async def _stored_size(output: UploadTarget) -> int:
    """Returns the size of the stored file, not the size the service reports."""
    stored = await get_storage_provider().stat_object(output.ref)
    if stored is None or not 0 < stored.size_bytes <= output.max_size_bytes:
        raise ComputeError("invalid_response", "The compute service's file is missing.")
    return stored.size_bytes
