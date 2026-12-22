# apps/api/utils/document_markdown.py

"""Shared document-to-markdown conversion, run by the document worker code.

Every function takes the document as bytes, or as an authorised stored object with the
workspace it belongs to. A platform object, or bytes, need no workspace.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Literal
from uuid import UUID

from core.exceptions.general import AppValidationError
from services.assets.utils import normalize_content_type
from services.compute.domain import StoredInput
from services.documents.markdown import bound_markdown
from services.documents.runner import run_document_operation
from services.documents.worker import (
    MARKDOWN_FORMAT,
    DocumentOcrRequiredError,
    DocumentRequestError,
    DocumentWorkerBusyError,
    DocumentWorkerError,
    DocumentWorkerLimitError,
    DocumentWorkerResult,
    DocumentWorkerTimeoutError,
)
from services.storage.paths import safe_filename
from utils.text_window import TextWindow, TextWindowError

_CONTENT_TYPE_EXTENSIONS = {
    "application/pdf": ".pdf",
    "application/msword": ".doc",
    "application/vnd.ms-excel": ".xls",
    "application/vnd.ms-powerpoint": ".ppt",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "text/html": ".html",
    "text/plain": ".txt",
    "text/markdown": ".md",
}


DocumentConversionCode = Literal[
    "too_large", "timeout", "ocr_required", "unreadable", "busy", "unavailable"
]


class DocumentConversionError(Exception):
    """Raised when a document cannot be converted to markdown.

    `code` says why: `too_large` when the converter passed its memory limit, `timeout`
    when it passed its time limit,
    `ocr_required` for a PDF with no text layer, `busy` when no worker or service instance
    came free in time, `unavailable` when nothing could run the call, and `unreadable` for anything
    else.
    """

    def __init__(self, message: str, *, code: DocumentConversionCode = "unreadable") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass(frozen=True)
class DocumentConversionResult:
    """Bounded Markdown and conversion facts returned by the worker."""

    markdown: str
    truncated: bool
    source: Literal["text", "converted"]


def document_content_type(content_type: str) -> str | None:
    """Returns the normalised type for a supported text or ingestible document."""
    from services.files.contract import contract_for_content_type

    try:
        entry = contract_for_content_type(content_type)
    except AppValidationError:
        return None
    return entry.content_type if entry.editable or entry.ingestible else None


async def convert_document_to_markdown(
    source: bytes | StoredInput,
    *,
    content_type: str,
    filename: str,
    max_bytes: int,
    workspace_id: UUID | None = None,
    strict_utf8: bool = False,
    web_page: bool = False,
) -> str:
    """Converts a document to bounded Markdown, replacing invalid UTF-8 unless strict."""
    result = await convert_document_to_markdown_result(
        source,
        content_type=content_type,
        filename=filename,
        max_bytes=max_bytes,
        workspace_id=workspace_id,
        strict_utf8=strict_utf8,
        web_page=web_page,
    )
    return result.markdown


async def convert_document_to_markdown_result(
    source: bytes | StoredInput,
    *,
    content_type: str,
    filename: str,
    max_bytes: int,
    workspace_id: UUID | None = None,
    strict_utf8: bool = False,
    web_page: bool = False,
) -> DocumentConversionResult:
    """Converts a document in a worker; `web_page` keeps a fetched page's main content only."""
    result = await _run(
        "to_markdown",
        source,
        content_type,
        filename,
        workspace_id=workspace_id,
        strict_utf8=strict_utf8,
        web_page=web_page,
        max_bytes=max_bytes,
    )
    return DocumentConversionResult(
        markdown=(result.data or b"").decode("utf-8"),
        truncated=result.value["truncated"],
        source=result.value["source"],
    )


@dataclass(frozen=True)
class WebPageResult:
    """One part of an HTML page in the requested format, with its title."""

    content: str
    title: str | None
    truncated: bool


async def render_web_page(
    data: bytes,
    *,
    output_format: Literal["markdown", "text", "html"],
    part: Literal["main", "body", "head", "full"],
    drop: tuple[str, ...],
    max_bytes: int,
) -> WebPageResult:
    """Renders one part of an HTML page in a worker; `drop` applies to the HTML format only.

    Raises:
        TextWindowError: If `part` is `head` or `full` and the format isn't HTML.
        DocumentConversionError: If the page can't be parsed.
    """
    result = await _run(
        "web_page",
        data,
        "text/html",
        "page.html",
        strict_utf8=False,
        format=output_format,
        part=part,
        drop=list(drop),
        max_bytes=max_bytes,
    )
    return WebPageResult(
        content=(result.data or b"").decode("utf-8"),
        title=result.value["title"],
        truncated=result.value["truncated"],
    )


async def read_page_facts(pages: Sequence[bytes]) -> list[dict[str, Any] | None]:
    """Returns each HTML page's title, description, canonical, robots, and `h1_count`.

    One worker call reads them all. A page that can't be parsed gives None.

    Raises:
        DocumentConversionError: If the call fails for every page.
    """
    result = await _run(
        "page_facts",
        b"".join(pages),
        "text/html",
        "page.html",
        strict_utf8=False,
        sizes=[len(page) for page in pages],
    )
    return result.value["pages"]


_WEB_INSPECTIONS = {
    "inspect_web_page": ("text/html", "page.html"),
    "read_sitemap": ("application/xml", "sitemap.xml"),
    "read_robots": ("text/plain", "robots.txt"),
    "find_bundle_tags": ("text/plain", "bundles.js"),
}


async def inspect_web_document(
    operation: Literal["inspect_web_page", "read_sitemap", "read_robots", "find_bundle_tags"],
    data: bytes,
    **args: Any,
) -> dict[str, Any]:
    """Returns typed facts about a page, sitemap, robots.txt, or script bundles from a worker.

    Raises:
        DocumentConversionError: If the body can't be parsed.
    """
    content_type, filename = _WEB_INSPECTIONS[operation]
    result = await _run(operation, data, content_type, filename, strict_utf8=False, **args)
    return result.value


def document_extension(filename: str, *, content_type: str | None = None) -> str:
    """Return a safe lower-case document extension."""
    suffix = PurePosixPath(safe_filename(filename)).suffix.lower()
    if suffix:
        return suffix
    if content_type:
        return _CONTENT_TYPE_EXTENSIONS.get(normalize_content_type(content_type), "")
    return ""


def truncate_markdown(markdown: str, *, max_bytes: int) -> str:
    """Bounds Markdown at a UTF-8 boundary, including the truncation marker."""
    return bound_markdown(markdown, max_bytes=max_bytes)[0]


@dataclass(frozen=True)
class DocumentWindowResult:
    window: TextWindow
    source: Literal["text", "converted"]


@dataclass(frozen=True)
class DocumentFindResult:
    total_bytes: int
    matches: list[tuple[int, str]]
    has_more: bool


async def read_document_window(
    data: bytes,
    *,
    content_type: str,
    filename: str,
    offset: int,
    max_bytes: int,
    strict_utf8: bool = True,
) -> DocumentWindowResult:
    """Converts the whole document and returns only the requested window from the worker."""
    result = await _run(
        "markdown_window",
        data,
        content_type,
        filename,
        strict_utf8=strict_utf8,
        offset=offset,
        max_bytes=max_bytes,
    )
    value = result.value
    window = TextWindow(
        content=value["content"],
        offset=value["offset"],
        end_offset=value["end_offset"],
        total_bytes=value["total_bytes"],
    )
    return DocumentWindowResult(window, value["source"])


async def find_document_text(
    data: bytes,
    *,
    content_type: str,
    filename: str,
    query: str,
    limit: int,
    strict_utf8: bool = True,
) -> DocumentFindResult:
    """Searches the whole converted document and returns bounded excerpts from the worker."""
    result = await _run(
        "find_markdown",
        data,
        content_type,
        filename,
        strict_utf8=strict_utf8,
        query=query,
        limit=limit,
    )
    value = result.value
    return DocumentFindResult(
        total_bytes=value["total_bytes"],
        matches=[(offset, excerpt) for offset, excerpt in value["matches"]],
        has_more=value["has_more"],
    )


async def _run(
    operation: str,
    source: bytes | StoredInput,
    content_type: str,
    filename: str,
    *,
    strict_utf8: bool,
    workspace_id: UUID | None = None,
    web_page: bool = False,
    **args: Any,
) -> DocumentWorkerResult:
    try:
        normalized = normalize_content_type(content_type)
        args |= {
            "content_type": normalized,
            "extension": document_extension(filename, content_type=normalized),
            "strict_utf8": strict_utf8,
            "web_page": web_page,
        }
        return await run_document_operation(
            operation,
            document_format=MARKDOWN_FORMAT,
            source=source,
            workspace_id=workspace_id,
            args=args,
        )
    except DocumentRequestError as exc:
        # Only window reads raise request errors: the offset or size doesn't fit the content.
        raise TextWindowError(exc.message) from None
    except DocumentWorkerTimeoutError as exc:
        raise DocumentConversionError(exc.message, code="timeout") from None
    except DocumentWorkerLimitError as exc:
        raise DocumentConversionError(exc.message, code="too_large") from None
    except DocumentOcrRequiredError:
        raise DocumentConversionError(
            "This PDF is a scan with no text layer, so it needs OCR.", code="ocr_required"
        ) from None
    except DocumentWorkerBusyError as exc:
        raise DocumentConversionError(exc.message, code="busy") from None
    except DocumentWorkerError as exc:
        raise DocumentConversionError(exc.message, code="unavailable") from None
    except AppValidationError as exc:
        raise DocumentConversionError(
            f"Document could not be converted to markdown: {exc.message}"
        ) from None
