# apps/api/integrations/google_drive/operations/download_file.py

"""Downloads one Drive file for Files, exporting Google's own types to Office formats."""

import base64
import binascii
from typing import Any

from core.exceptions.general import AppValidationError
from core.exceptions.integration import (
    IntegrationDownloadTooLargeError,
    IntegrationValidationError,
)
from services.files.contract import contract_for_content_type, max_size_bytes
from services.integrations.mcp import McpClient

from ..client import PROVIDER_KEY, call_drive_tool
from .utils import file_item, invalid_reply, payload_object

MAX_SAVE_BYTES = 20 * 1024 * 1024
# Google repeats the base64 as a text part, so a reply is about 2.7 times the file.
SAVE_REPLY_BYTES = MAX_SAVE_BYTES * 8 // 3 + 1024 * 1024
OFFICE_EXPORTS = {
    "application/vnd.google-apps.document": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ),
    "application/vnd.google-apps.spreadsheet": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    ),
    "application/vnd.google-apps.presentation": (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    ),
}
UNSUPPORTED_MESSAGE = (
    "Files can't keep this type of Google Drive file. Choose a Google Doc, Sheet, Slides "
    "deck, PDF, Office file, image, video, audio, or text file."
)
_ZIP_MAGIC = b"PK\x03\x04"
_OPERATION = "save_to_files"


def saved_type(mime_type: str | None) -> str | None:
    """Returns the type Files keeps for a Drive file, or None when Files can't keep it."""
    if mime_type in OFFICE_EXPORTS:
        return OFFICE_EXPORTS[mime_type]
    try:
        contract = contract_for_content_type(mime_type or "")
    except AppValidationError:
        return None
    return None if contract.server_written else contract.content_type


async def download_file(
    client: McpClient, *, account_id: str, file_id: str
) -> tuple[dict[str, Any], bytes, str]:
    """Returns the file's details, its bytes, and the type to save them as."""
    metadata = payload_object(
        await call_drive_tool(
            client,
            "get_file_metadata",
            {"fileId": file_id, "excludeContentSnippets": True, "includeRichMetadata": True},
            operation=_OPERATION,
        ),
        operation=_OPERATION,
    )
    mime_type = metadata.get("mimeType")
    if metadata.get("id") != file_id or not isinstance(mime_type, str):
        raise invalid_reply(_OPERATION)
    source = file_item(metadata, account_id=account_id, operation=_OPERATION)
    content_type = saved_type(mime_type)
    if content_type is None:
        raise unsupported_save_error()
    limit = min(MAX_SAVE_BYTES, max_size_bytes(contract_for_content_type(content_type)))
    # Drive knows the size of an uploaded file, so an oversized one costs no download.
    if source["size_bytes"] is not None and source["size_bytes"] > limit:
        raise _too_large(limit)
    export = OFFICE_EXPORTS.get(mime_type)
    arguments = {"fileId": file_id, **({"exportMimeType": export} if export else {})}
    try:
        data = await call_drive_tool(
            client, "download_file_content", arguments, operation=_OPERATION
        )
    except IntegrationDownloadTooLargeError:
        raise _too_large(limit) from None
    encoded = payload_object(data, operation=_OPERATION).get("content")
    if not isinstance(encoded, str):
        raise invalid_reply(_OPERATION)
    if len(encoded) > -(-limit // 3) * 4:
        raise _too_large(limit)
    try:
        content = base64.b64decode(encoded, validate=True)
    except binascii.Error:
        raise invalid_reply(_OPERATION) from None
    if len(content) > limit:
        raise _too_large(limit)
    # Without the export Google sends plain text, which must not be saved as an Office file.
    if export and not content.startswith(_ZIP_MAGIC):
        raise invalid_reply(_OPERATION)
    return source, content, content_type


def unsupported_save_error() -> IntegrationValidationError:
    return IntegrationValidationError(
        UNSUPPORTED_MESSAGE,
        provider_key=PROVIDER_KEY,
        operation=_OPERATION,
        error_code="unsupported_file_type",
    )


def _too_large(limit: int) -> IntegrationValidationError:
    return IntegrationValidationError(
        f"This file is over the {limit // (1024 * 1024)} MiB limit for saving Google Drive "
        "files. Read it with google_drive_read_file instead.",
        provider_key=PROVIDER_KEY,
        operation=_OPERATION,
        error_code="file_too_large",
    )
