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
    MAX_SIGNED_INPUTS,
    ComputeError,
    ComputeResult,
    StoredInput,
    UploadTarget,
)
from services.compute.utils import require_workspace_objects
from services.media.utils import stage_media_input
from services.storage.domain import StorageObjectRef
from services.storage.factory import get_storage_provider
from services.storage.utils import discard_object, service_transfer_url
from utils.isolated_service import IsolatedService, post_isolated_operation

logger = logging.getLogger(__name__)

# Signed URLs outlive the request by this much, which covers clock differences.
_URL_ALLOWANCE_SECONDS = 60


async def run_compute_operation(
    operation: str,
    *,
    workspace_id: UUID | None,
    args: dict[str, Any],
    payload: Sequence[bytes | StoredInput],
    document_format: str | None = None,
    output: UploadTarget | None = None,
    timeout_seconds: float,
) -> ComputeResult:
    """Runs an operation such as `dataset.query`, and returns its result once its file is stored.

    The caller must have authorised every stored input for `workspace_id`; without a
    workspace, only platform objects are allowed. When any part of `payload` is stored, or its
    bytes pass the inline limit, every part of bytes travels through staging. The service gets
    one signed GET per part and one signed PUT for `output`, which is create-only. A failed call
    deletes that object, though an upload still running can land afterwards.
    """
    require_workspace_objects(workspace_id, payload, output)
    staged: list[StorageObjectRef] = []
    try:
        data = _inline_bytes(payload)
        inputs: list[StoredInput] = []
        if data is None:
            if len(payload) > MAX_SIGNED_INPUTS:
                raise ComputeError(
                    "request",
                    f"This work has {len(payload)} files and the limit is {MAX_SIGNED_INPUTS}. "
                    "Split it into smaller calls.",
                )
            for part in payload:
                if isinstance(part, bytes):
                    # The staging lifecycle rule removes what a stopped process leaves behind.
                    ref = await stage_media_input(workspace_id, part, extension=".bin")
                    staged.append(ref)
                    part = StoredInput(ref, len(part))
                inputs.append(part)
        arguments = {
            "args": args,
            "data": None if data is None else base64.b64encode(data).decode(),
        }
        if document_format is not None:
            arguments["format"] = document_format
        return await _run_signed(
            operation, arguments, inputs=inputs, output=output, timeout_seconds=timeout_seconds
        )
    finally:
        for ref in staged:
            await discard_object(get_storage_provider(), ref)


def _inline_bytes(payload: Sequence[bytes | StoredInput]) -> bytes | None:
    """Returns the bytes to send in the request, or None when they travel as signed inputs."""
    parts = [part for part in payload if isinstance(part, bytes)]
    if not parts or len(parts) < len(payload) or sum(map(len, parts)) > MAX_INLINE_BYTES:
        return None
    return b"".join(parts)


async def _run_signed(
    operation: str,
    arguments: dict[str, Any],
    *,
    inputs: Sequence[StoredInput],
    output: UploadTarget | None,
    timeout_seconds: float,
) -> ComputeResult:
    # An instance may have to start first, so waiting for one gets as long as the work.
    service_seconds = math.ceil(timeout_seconds)
    request_seconds = service_seconds * 2
    expires_in = timedelta(seconds=request_seconds + _URL_ALLOWANCE_SECONDS)
    request = {
        "operation": operation,
        "timeout_seconds": service_seconds,
        "inputs": await asyncio.gather(*(_signed_input(item, expires_in) for item in inputs)),
        "outputs": [await _signed_output(output, expires_in)] if output else [],
        "arguments": arguments,
    }
    try:
        service = IsolatedService(
            label="compute service",
            url=str(settings.COMPUTE_URL),
            auth=settings.COMPUTE_AUTH,
            shared_secret=settings.COMPUTE_SHARED_SECRET,
            error=ComputeError,
        )
        body = await post_isolated_operation(service, request, request_seconds=request_seconds)
        value, data = _read_result(body)
        return ComputeResult(value, data, await _stored_size(output) if output else 0)
    except BaseException as exc:
        if output is not None:
            await discard_object(get_storage_provider(), output.ref)
        if isinstance(exc, ComputeError):
            # The message can quote a person's data, so only the code is logged.
            logger.info(
                "Compute operation failed", extra={"operation": operation, "code": exc.code}
            )
        raise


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
    return {
        "url": service_transfer_url(signed.url),
        "headers": signed.headers,
        # Storage refuses a larger body, so the service says so instead of trying the upload.
        "max_size_bytes": output.max_size_bytes,
    }


def _read_result(body: dict[str, Any]) -> tuple[dict[str, Any], bytes | None]:
    result = body.get("result")
    value = result.get("value") if isinstance(result, dict) else None
    if not isinstance(value, dict):
        raise _invalid_response()
    encoded = result.get("data")
    if encoded is None:
        return value, None
    try:
        return value, base64.b64decode(encoded, validate=True)
    except (TypeError, ValueError) as exc:
        raise _invalid_response() from exc


def _invalid_response() -> ComputeError:
    return ComputeError("invalid_response", "The compute service gave an invalid answer.")


async def _stored_size(output: UploadTarget) -> int:
    """Returns the size of the stored file, not the size the service reports."""
    stored = await get_storage_provider().stat_object(output.ref)
    if stored is None or not 0 < stored.size_bytes <= output.max_size_bytes:
        raise ComputeError("invalid_response", "The compute service's file is missing.")
    return stored.size_bytes
