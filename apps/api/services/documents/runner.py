# apps/api/services/documents/runner.py

"""Runs document work in the compute service, or in this process's workers without one."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

from core.exceptions.general import AppValidationError
from core.settings import settings
from services.compute import run_compute_operation
from services.compute.domain import ComputeError, StoredInput, UploadTarget
from services.compute.utils import require_workspace_objects
from services.documents.worker import (
    DocumentWorkerBusyError,
    DocumentWorkerError,
    DocumentWorkerLimitError,
    DocumentWorkerPool,
    DocumentWorkerResult,
    DocumentWorkerTimeoutError,
    checked_args,
    document_error,
    get_document_worker_pool,
)
from services.media.utils import staging_ref
from services.storage.factory import get_storage_provider
from services.storage.utils import discard_object

# The service uploads an edited file, because its size isn't known before the work runs.
_FILE_OPERATION = "edit"


async def run_document_operation(
    operation: str,
    *,
    document_format: str,
    source: bytes | StoredInput,
    workspace_id: UUID | None = None,
    args: dict[str, Any] | None = None,
    attachments: Sequence[bytes] = (),
) -> DocumentWorkerResult:
    """Runs one worker operation and returns its JSON result and output bytes.

    A stored `source` must be an object the caller authorised for `workspace_id`. Without a
    workspace, it must be a platform object. Edits need a workspace.
    """
    size_bytes = source.size_bytes if isinstance(source, StoredInput) else len(source)
    request_args = checked_args(
        args,
        document_format=document_format,
        size_bytes=size_bytes,
        attachments=attachments,
        max_source_bytes=settings.DOCUMENT_TOOLS_MAX_SOURCE_BYTES,
    )
    try:
        require_workspace_objects(workspace_id, [source])
        if settings.COMPUTE_URL:
            # The service refuses an empty download, and the worker explains an empty file.
            payload = [source if size_bytes else b"", *attachments]
            return await _run_in_service(
                operation, document_format, payload, workspace_id, request_args
            )
    except ComputeError as exc:
        raise _document_error(exc, document_format) from exc
    if isinstance(source, StoredInput):
        source = await get_storage_provider().get_object(source.ref)
    return await get_document_worker_pool().run(
        operation, document_format=document_format, data=source, args=args, attachments=attachments
    )


async def _run_in_service(
    operation: str,
    document_format: str,
    payload: Sequence[bytes | StoredInput],
    workspace_id: UUID | None,
    request_args: dict[str, Any],
) -> DocumentWorkerResult:
    output = None
    if operation == _FILE_OPERATION:
        if workspace_id is None:
            raise ValueError("A document edit needs a workspace")
        output = UploadTarget(
            staging_ref(workspace_id, uuid4(), 0, f".{document_format}"),
            "application/octet-stream",
            settings.DOCUMENT_TOOLS_MAX_SOURCE_BYTES,
        )
    result = await run_compute_operation(
        f"document.{operation}",
        workspace_id=workspace_id,
        args=request_args,
        payload=payload,
        document_format=document_format,
        output=output,
        timeout_seconds=settings.DOCUMENT_TOOLS_TIMEOUT_SECONDS,
    )
    if output is None:
        return DocumentWorkerResult(result.value, result.data)
    provider = get_storage_provider()
    try:
        return DocumentWorkerResult(result.value, await provider.get_object(output.ref))
    finally:
        await discard_object(provider, output.ref)


def _document_error(exc: ComputeError, document_format: str) -> AppValidationError:
    """Returns the error a worker in this process would raise for the same failure."""
    match exc.code:
        case "timeout":
            return DocumentWorkerTimeoutError(DocumentWorkerPool.limit_message)
        case "resource_limit" | "input_too_large" | "output_too_large":
            return DocumentWorkerLimitError(DocumentWorkerPool.limit_message)
        case "busy":
            return DocumentWorkerBusyError("Document processing is busy. Try again shortly.")
        case "unavailable":
            return DocumentWorkerError(
                "Document processing isn't available right now. Try again shortly."
            )
    return document_error(exc.code, exc.message, document_format)
