# apps/api/services/documents/worker.py

"""Process-local pool of document worker processes.

Each worker runs with address-space and CPU limits on top of the isolation
every worker pool gives.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from core.exceptions.general import AppValidationError
from core.settings import settings
from services.documents.precheck import OFFICE_FORMATS, PackageLimits
from utils.worker_pool import WorkerPool

_DEFAULT_HANDLERS = "services.documents.handlers"
_MAX_REJECTION_MESSAGE_CHARS = 300
# Plain-text formats that only the table read accepts.
TABLE_FORMATS = frozenset({"csv", "tsv", "json"})
# Markdown conversions accept any supported source; the handler resolves its format.
MARKDOWN_FORMAT = "markdown"


class DocumentRejectedError(AppValidationError):
    """The Office file was refused or couldn't be opened."""


class DocumentRequestError(AppValidationError):
    """The request names a sheet, range, or part the file doesn't have."""


class DocumentWorkerError(AppValidationError):
    """The document worker stopped before it finished the call."""


class DocumentWorkerLimitError(DocumentWorkerError):
    """The document worker passed its time or memory limit and was stopped."""


class DocumentWorkerTimeoutError(DocumentWorkerLimitError):
    """The document worker passed its wall-clock limit, which a busy host can cause."""


class DocumentWorkerBusyError(DocumentWorkerError):
    """Every document worker stayed in use for the whole wait."""


class DocumentOcrRequiredError(AppValidationError):
    """The PDF has no text layer, so the system can't read it."""


@dataclass(frozen=True)
class DocumentWorkerResult:
    value: dict[str, Any]
    data: bytes | None


class DocumentWorkerPool(WorkerPool):
    """Own the document worker processes for one application process."""

    module = "services.documents.worker_process"
    subject = "document"
    limit_message = "Processing the document stopped because it passed the time or memory limit."
    error = DocumentWorkerError
    limit_error = DocumentWorkerLimitError
    timeout_error = DocumentWorkerTimeoutError
    busy_error = DocumentWorkerBusyError

    def __init__(
        self,
        *,
        workers: int,
        timeout_seconds: float,
        memory_bytes: int,
        max_source_bytes: int,
        limits: PackageLimits,
        handlers: str = _DEFAULT_HANDLERS,
    ) -> None:
        super().__init__(
            workers=workers,
            timeout_seconds=timeout_seconds,
            max_result_bytes=max_source_bytes,
            config={
                "handlers": handlers,
                "memory_bytes": memory_bytes,
                "cpu_seconds": math.ceil(timeout_seconds) + 1,
                "limits": asdict(limits),
            },
        )
        self._max_source_bytes = max_source_bytes

    @classmethod
    def from_settings(cls) -> DocumentWorkerPool:
        return cls(
            workers=settings.DOCUMENT_TOOLS_WORKERS,
            timeout_seconds=settings.DOCUMENT_TOOLS_TIMEOUT_SECONDS,
            memory_bytes=settings.DOCUMENT_TOOLS_WORKER_MEMORY_BYTES,
            max_source_bytes=settings.DOCUMENT_TOOLS_MAX_SOURCE_BYTES,
            limits=PackageLimits(
                max_entries=settings.DOCUMENT_TOOLS_MAX_ZIP_ENTRIES,
                max_uncompressed_bytes=settings.DOCUMENT_TOOLS_MAX_UNCOMPRESSED_BYTES,
                max_compression_ratio=settings.DOCUMENT_TOOLS_MAX_COMPRESSION_RATIO,
            ),
        )

    async def run(
        self,
        operation: str,
        *,
        document_format: str,
        data: bytes,
        args: dict[str, Any] | None = None,
        attachments: Sequence[bytes] = (),
    ) -> DocumentWorkerResult:
        """Runs one operation in a worker and returns its JSON result and output bytes.

        Attachments, such as images an edit adds, travel after the file bytes.
        """
        request_args = checked_args(
            args,
            document_format=document_format,
            size_bytes=len(data),
            attachments=attachments,
            max_source_bytes=self._max_source_bytes,
        )
        header = {"operation": operation, "format": document_format, "args": request_args}
        response, payload = await self.call(header, data, *attachments)
        if response.get("ok") is True:
            return DocumentWorkerResult(response["result"], payload or None)
        raise document_error(
            str(response.get("error")), str(response.get("message", "")), document_format
        )


def checked_args(
    args: dict[str, Any] | None,
    *,
    document_format: str,
    size_bytes: int,
    attachments: Sequence[bytes],
    max_source_bytes: int,
) -> dict[str, Any]:
    """Returns the arguments a worker takes, after checking the format and total size."""
    if document_format not in OFFICE_FORMATS | TABLE_FORMATS | {MARKDOWN_FORMAT}:
        raise DocumentRejectedError("Only .pptx, .xlsx, .docx, and table files are supported.")
    if size_bytes + sum(len(item) for item in attachments) > max_source_bytes:
        raise DocumentRejectedError("The file is larger than document tools allow.")
    request_args = dict(args or {})
    if attachments:
        request_args["attachment_sizes"] = [len(item) for item in attachments]
    return request_args


def document_error(code: str, message: str, document_format: str) -> AppValidationError:
    """Returns the error for a code that the worker code reports."""
    message = message[:_MAX_REJECTION_MESSAGE_CHARS]
    match code:
        case "rejected":
            return DocumentRejectedError(message or "The file was refused.")
        case "request":
            return DocumentRequestError(message or "The request doesn't match the file.")
        case "ocr_required":
            return DocumentOcrRequiredError("The PDF has no text layer.")
        case "unreadable":
            return DocumentRejectedError(
                f"The file couldn't be opened as a .{document_format} file."
            )
    return DocumentWorkerError("The document worker couldn't run the requested operation.")


_default_pool: DocumentWorkerPool | None = None


def get_document_worker_pool() -> DocumentWorkerPool:
    """Return the process-wide pool, creating it on first use."""
    global _default_pool
    if _default_pool is None:
        _default_pool = DocumentWorkerPool.from_settings()
    return _default_pool


async def close_document_worker_pool() -> None:
    """Close and discard the process-wide pool."""
    global _default_pool
    pool, _default_pool = _default_pool, None
    if pool is not None:
        await pool.close()
