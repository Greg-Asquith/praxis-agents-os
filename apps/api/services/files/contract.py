# apps/api/services/files/contract.py

"""Canonical file-type policy published to file services and integration providers."""

import asyncio
from dataclasses import dataclass
from enum import StrEnum

from core.exceptions.general import AppValidationError
from core.settings import settings
from services.assets.utils import normalize_content_type
from services.files.utils import normalize_extension
from services.storage.factory import get_storage_provider


class FileCategory(StrEnum):
    """Supported file policy categories."""

    EDITABLE_TEXT = "editable_text"
    INGESTIBLE_DOCUMENT = "ingestible_document"
    IMAGE = "image"
    VIDEO = "video"
    AUDIO = "audio"


@dataclass(frozen=True)
class FileContractEntry:
    """Policy for one accepted MIME type."""

    category: FileCategory
    content_type: str
    extensions: tuple[str, ...]
    max_size_setting: str
    editable: bool
    ingestible: bool
    # Raises the limit for workspace uploads that go straight to storage.
    upload_max_size_setting: str | None = None
    # Content the server cleans before it writes it; an upload would reach storage uncleaned.
    server_written: bool = False


FILE_CONTRACT: tuple[FileContractEntry, ...] = (
    FileContractEntry(
        category=FileCategory.EDITABLE_TEXT,
        content_type="text/plain",
        extensions=(".txt", ".mmd", ".srt"),
        max_size_setting="MAX_FILE_SIZE_DOCUMENT",
        editable=True,
        ingestible=False,
    ),
    FileContractEntry(
        category=FileCategory.EDITABLE_TEXT,
        content_type="text/markdown",
        extensions=(".md", ".markdown", ".mdx"),
        max_size_setting="MAX_FILE_SIZE_DOCUMENT",
        editable=True,
        ingestible=False,
    ),
    FileContractEntry(
        category=FileCategory.EDITABLE_TEXT,
        content_type="text/csv",
        extensions=(".csv",),
        max_size_setting="MAX_FILE_SIZE_DOCUMENT",
        editable=True,
        ingestible=False,
    ),
    FileContractEntry(
        category=FileCategory.EDITABLE_TEXT,
        content_type="application/json",
        extensions=(".json",),
        max_size_setting="MAX_FILE_SIZE_DOCUMENT",
        editable=True,
        ingestible=False,
    ),
    FileContractEntry(
        category=FileCategory.EDITABLE_TEXT,
        content_type="text/html",
        extensions=(".html",),
        max_size_setting="MAX_FILE_SIZE_DOCUMENT",
        editable=True,
        ingestible=False,
    ),
    FileContractEntry(
        category=FileCategory.INGESTIBLE_DOCUMENT,
        content_type="application/pdf",
        extensions=(".pdf",),
        max_size_setting="MAX_FILE_SIZE_DOCUMENT",
        editable=False,
        ingestible=True,
    ),
    FileContractEntry(
        category=FileCategory.INGESTIBLE_DOCUMENT,
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        extensions=(".docx",),
        max_size_setting="MAX_FILE_SIZE_DOCUMENT",
        editable=False,
        ingestible=True,
    ),
    FileContractEntry(
        category=FileCategory.INGESTIBLE_DOCUMENT,
        content_type="application/msword",
        extensions=(".doc",),
        max_size_setting="MAX_FILE_SIZE_DOCUMENT",
        editable=False,
        ingestible=True,
    ),
    FileContractEntry(
        category=FileCategory.INGESTIBLE_DOCUMENT,
        content_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        extensions=(".pptx",),
        max_size_setting="MAX_FILE_SIZE_DOCUMENT",
        editable=False,
        ingestible=True,
    ),
    FileContractEntry(
        category=FileCategory.INGESTIBLE_DOCUMENT,
        content_type="application/vnd.ms-powerpoint",
        extensions=(".ppt",),
        max_size_setting="MAX_FILE_SIZE_DOCUMENT",
        editable=False,
        ingestible=True,
    ),
    FileContractEntry(
        category=FileCategory.INGESTIBLE_DOCUMENT,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        extensions=(".xlsx",),
        max_size_setting="MAX_FILE_SIZE_DOCUMENT",
        editable=False,
        ingestible=True,
    ),
    FileContractEntry(
        category=FileCategory.INGESTIBLE_DOCUMENT,
        content_type="application/vnd.ms-excel",
        extensions=(".xls",),
        max_size_setting="MAX_FILE_SIZE_DOCUMENT",
        editable=False,
        ingestible=True,
    ),
    FileContractEntry(
        category=FileCategory.IMAGE,
        content_type="image/png",
        extensions=(".png",),
        max_size_setting="MAX_FILE_SIZE_IMAGE",
        editable=False,
        ingestible=False,
    ),
    FileContractEntry(
        category=FileCategory.IMAGE,
        content_type="image/jpeg",
        extensions=(".jpg", ".jpeg"),
        max_size_setting="MAX_FILE_SIZE_IMAGE",
        editable=False,
        ingestible=False,
    ),
    FileContractEntry(
        category=FileCategory.IMAGE,
        content_type="image/webp",
        extensions=(".webp",),
        max_size_setting="MAX_FILE_SIZE_IMAGE",
        editable=False,
        ingestible=False,
    ),
    FileContractEntry(
        category=FileCategory.IMAGE,
        content_type="image/svg+xml",
        extensions=(".svg",),
        max_size_setting="MAX_FILE_SIZE_IMAGE",
        editable=False,
        ingestible=False,
        server_written=True,
    ),
    FileContractEntry(
        category=FileCategory.VIDEO,
        content_type="video/mp4",
        extensions=(".mp4",),
        max_size_setting="MAX_FILE_SIZE_VIDEO",
        editable=False,
        ingestible=False,
        upload_max_size_setting="MAX_FILE_SIZE_SOURCE_VIDEO",
    ),
    FileContractEntry(
        category=FileCategory.VIDEO,
        content_type="video/quicktime",
        extensions=(".mov",),
        max_size_setting="MAX_FILE_SIZE_VIDEO",
        editable=False,
        ingestible=False,
        upload_max_size_setting="MAX_FILE_SIZE_SOURCE_VIDEO",
    ),
    FileContractEntry(
        category=FileCategory.VIDEO,
        content_type="video/webm",
        extensions=(".webm",),
        max_size_setting="MAX_FILE_SIZE_VIDEO",
        editable=False,
        ingestible=False,
        upload_max_size_setting="MAX_FILE_SIZE_SOURCE_VIDEO",
    ),
    FileContractEntry(
        category=FileCategory.AUDIO,
        content_type="audio/mpeg",
        extensions=(".mp3",),
        max_size_setting="MAX_FILE_SIZE_AUDIO",
        editable=False,
        ingestible=False,
    ),
    FileContractEntry(
        category=FileCategory.AUDIO,
        content_type="audio/mp4",
        extensions=(".m4a",),
        max_size_setting="MAX_FILE_SIZE_AUDIO",
        editable=False,
        ingestible=False,
    ),
    FileContractEntry(
        category=FileCategory.AUDIO,
        content_type="audio/wav",
        extensions=(".wav",),
        max_size_setting="MAX_FILE_SIZE_AUDIO",
        editable=False,
        ingestible=False,
    ),
)

_CONTRACT_BY_CONTENT_TYPE = {entry.content_type: entry for entry in FILE_CONTRACT}


def _validate_contract() -> None:
    seen_extensions: dict[str, str] = {}
    for entry in FILE_CONTRACT:
        if _CONTRACT_BY_CONTENT_TYPE[entry.content_type] is not entry:
            raise RuntimeError(f"Duplicate file content type: {entry.content_type}")
        for extension in entry.extensions:
            owner = seen_extensions.setdefault(extension, entry.content_type)
            if owner != entry.content_type:
                raise RuntimeError(
                    f"File extension {extension} maps to both {owner} and {entry.content_type}"
                )


def contract_for_content_type(content_type: str) -> FileContractEntry:
    """Return the file contract entry for an accepted MIME type."""
    normalized = normalize_content_type(content_type)
    entry = _CONTRACT_BY_CONTENT_TYPE.get(normalized)
    if entry is None:
        raise AppValidationError("Unsupported file type", field="content_type")
    return entry


def require_matching_pair(content_type: str, extension: str) -> FileContractEntry:
    """Return the contract entry when MIME type and extension are an allowed pair."""
    entry = contract_for_content_type(content_type)
    normalized_extension = normalize_extension(extension)
    if normalized_extension not in entry.extensions:
        raise AppValidationError("File extension does not match file type", field="extension")
    return entry


async def require_safe_content(entry: FileContractEntry, content: bytes) -> None:
    """Refuse content of a server-written type that hasn't been cleaned."""
    if entry.server_written:
        # The only such type; the import waits until an SVG is written.
        from services.files.svg import require_clean_svg

        # Parsing a large SVG takes long enough to hold up other requests.
        await asyncio.to_thread(require_clean_svg, content)


def max_size_bytes(entry: FileContractEntry) -> int:
    """Resolve the byte limit for any file the server writes or reads into memory."""
    return _size_setting(entry.max_size_setting)


def stored_max_size_bytes(entry: FileContractEntry) -> int:
    """Returns the limit for content that reaches storage without passing through API memory."""
    return _size_setting(entry.upload_max_size_setting or entry.max_size_setting)


def upload_max_size_bytes(entry: FileContractEntry) -> int:
    """Returns the workspace upload limit, raised only when the provider signs direct uploads."""
    if not get_storage_provider().signs_direct_uploads:
        return max_size_bytes(entry)
    return stored_max_size_bytes(entry)


def require_written_size(entry: FileContractEntry, size_bytes: int) -> None:
    """Rejects server-written content over the contract limit for its type."""
    limit = max_size_bytes(entry)
    if size_bytes > limit:
        raise AppValidationError(
            "File content is too large",
            field="content",
            details={"content_bytes": size_bytes, "max_bytes": limit},
        )


def _size_setting(name: str) -> int:
    try:
        return int(getattr(settings, name))
    except AttributeError as exc:
        raise RuntimeError(f"Missing file size setting: {name}") from exc


def tool_result_max_size_bytes(content_type: str = "application/json") -> int:
    """Returns the shared retrieval and storage limit for a retained tool result."""
    return min(
        settings.MAX_FILE_SIZE_AGENT_FILE,
        max_size_bytes(contract_for_content_type(content_type)),
    )


def is_ingestible(content_type: str) -> bool:
    """Return whether the file type should be extracted to markdown."""
    return contract_for_content_type(content_type).ingestible


def is_editable(content_type: str) -> bool:
    """Return whether the file type supports text edits."""
    return contract_for_content_type(content_type).editable


_validate_contract()
