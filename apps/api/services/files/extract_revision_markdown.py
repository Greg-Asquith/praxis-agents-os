# apps/api/services/files/extract_revision_markdown.py

"""Converts one stored file revision to Markdown with the document worker code."""

import logging
from uuid import UUID

from core.settings import settings
from services.compute.domain import StoredInput
from services.files.domain import ExtractionFailedError, ExtractionTimedOutError
from services.jobs.domain import JobDeferredError
from utils.document_markdown import DocumentConversionError, convert_document_to_markdown

logger = logging.getLogger(__name__)

# What each conversion failure tells the user; retrying gives the same result.
FAILURE_MESSAGES = {
    "too_large": (
        "This file is too large to read. Upload a smaller version, such as one with "
        "lower-resolution images."
    ),
    "unreadable": "This file couldn't be read. Check that it opens, then upload it again.",
    "ocr_required": (
        "This PDF is a scan with no text in it. Upload a version with selectable text, "
        "or the original document."
    ),
}
# How long extraction waits before trying again when no worker or instance is free.
BUSY_WAIT_SECONDS = 15.0


async def extract_revision_markdown(
    source: StoredInput,
    *,
    workspace_id: UUID | None,
    content_type: str,
    filename: str,
    revision_id: UUID,
) -> str:
    """Returns the revision's bounded Markdown. `workspace_id` is None for a platform File.

    Raises:
        ExtractionFailedError: If the file can't be converted, with a message for the user.
        JobDeferredError: If no worker or instance came free, so the job waits its turn.
        ExtractionTimedOutError: If conversion passed its time limit, so a retry can succeed.
        DocumentConversionError: If nothing could run the call, so a retry can succeed.
    """
    try:
        return await convert_document_to_markdown(
            source,
            workspace_id=workspace_id,
            content_type=content_type,
            filename=filename,
            max_bytes=settings.FILES_MAX_MARKDOWN_BYTES,
        )
    except DocumentConversionError as exc:
        if exc.code == "busy":
            raise JobDeferredError(exc.message, delay_seconds=BUSY_WAIT_SECONDS) from None
        if exc.code == "timeout":
            raise ExtractionTimedOutError(exc.message) from None
        if exc.code not in FAILURE_MESSAGES:
            raise
        # The user sees what to do next; the log keeps the converter's own reason.
        logger.warning(
            "File extraction failed without retry",
            extra={"revision_id": str(revision_id), "code": exc.code, "reason": exc.message},
        )
        raise ExtractionFailedError(FAILURE_MESSAGES[exc.code]) from exc
