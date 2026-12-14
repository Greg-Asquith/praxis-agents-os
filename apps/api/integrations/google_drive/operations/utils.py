# apps/api/integrations/google_drive/operations/utils.py

"""Validates Drive MCP data and frames the text people outside the workspace can write."""

from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from pydantic import ValidationError

from core.exceptions.integration import IntegrationValidationError
from services.agents.runtime.untrusted import UntrustedNode

from ..client import PROVIDER_KEY
from ..references import GoogleDriveFileReference

GOOGLE_FOLDER_TYPE = "application/vnd.google-apps.folder"
# Every address at a consumer domain is a different person, so none counts as a colleague.
CONSUMER_DOMAINS = frozenset({"gmail.com", "googlemail.com"})
_VIEW_HOSTS = frozenset({"drive.google.com", "docs.google.com"})
_FILE_TYPES = {
    "application/vnd.google-apps.document": "Google Doc",
    "application/vnd.google-apps.spreadsheet": "Google Sheet",
    "application/vnd.google-apps.presentation": "Google Slides",
    "application/vnd.google-apps.form": "Google Form",
    "application/vnd.google-apps.shortcut": "Shortcut",
    GOOGLE_FOLDER_TYPE: "Folder",
    "application/pdf": "PDF",
    "application/msword": "Word document",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "Word document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "Excel workbook",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": (
        "PowerPoint presentation"
    ),
    "text/csv": "CSV file",
    "text/plain": "Text file",
    "image/png": "PNG image",
    "image/jpeg": "JPEG image",
}
_KINDS = {
    GOOGLE_FOLDER_TYPE: "folder",
    "application/vnd.google-apps.document": "document",
    "application/msword": "document",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "document",
    "text/plain": "document",
    "application/vnd.google-apps.spreadsheet": "spreadsheet",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "spreadsheet",
    "text/csv": "spreadsheet",
    "application/vnd.google-apps.presentation": "presentation",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "presentation",
    "application/pdf": "pdf",
}


def file_kind(mime_type: str | None) -> str:
    """A stable kind for the file's icon; the type label is display text."""
    if mime_type and mime_type.startswith("image/"):
        return "image"
    return _KINDS.get(mime_type or "", "file")


def untrusted(file_id: str, value: object, limit: int = 500) -> UntrustedNode:
    """Frames Drive text with the file it came from."""
    return UntrustedNode(
        source_kind="google_drive_file",
        source_ref=file_id,
        content=value[:limit] if isinstance(value, str) else "",
    )


def quoted(text: str) -> str:
    """Escapes text for a single-quoted value in Google's Drive query."""
    return " ".join(text.split()).replace("\\", "\\\\").replace("'", "\\'")


def invalid_reply(operation: str) -> IntegrationValidationError:
    return IntegrationValidationError(
        "Google Drive returned data Praxis couldn't read.",
        provider_key=PROVIDER_KEY,
        operation=operation,
    )


def payload_object(data: Any, *, operation: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise invalid_reply(operation)
    return data


def file_item(raw: Any, *, account_id: str, operation: str) -> dict[str, Any]:
    """Returns one Drive file as a typed row, keeping only colleagues' email addresses."""
    file = payload_object(raw, operation=operation)
    mime_type = file.get("mimeType") if isinstance(file.get("mimeType"), str) else None
    try:
        reference = GoogleDriveFileReference(
            account_id=account_id,
            file_id=file.get("id"),
            label="Google Drive file",
            mime_type=mime_type[:255] if mime_type else None,
        )
    except ValidationError:
        raise invalid_reply(operation) from None
    file_id = reference.file_id
    owner = file.get("ownerName") or colleague_email(file.get("owner"), account_id)
    return {
        "reference": reference,
        "name": untrusted(file_id, file.get("title")),
        "file_type": _FILE_TYPES.get(mime_type or "", "File"),
        "kind": file_kind(mime_type),
        "mime_type": untrusted(file_id, mime_type, 255),
        "owner": untrusted(file_id, owner, 320) if isinstance(owner, str) and owner else None,
        "modified_at": timestamp(file.get("modifiedTime")),
        "size_bytes": _size(file.get("fileSize")),
        "web_url": view_url(file.get("viewUrl")),
    }


def colleague_email(value: object, account_id: str) -> str | None:
    """Returns the address when it is the person's own or in their organisation's domain."""
    if not isinstance(value, str) or "@" not in value:
        return None
    email = value.strip().lower()
    if email == account_id:
        return email
    domain = account_id.rpartition("@")[2]
    if domain in CONSUMER_DOMAINS or email.rpartition("@")[2] != domain:
        return None
    return email


def timestamp(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return None
    return value


def view_url(value: object) -> str | None:
    """Returns Google's view link only when it points at Drive or Docs over HTTPS."""
    if not isinstance(value, str) or len(value) > 2_000:
        return None
    parts = urlsplit(value)
    if parts.scheme != "https" or parts.hostname not in _VIEW_HOSTS or parts.username:
        return None
    return value


def files_page(data: Any, *, account_id: str, limit: int, operation: str) -> dict[str, Any]:
    payload = payload_object(data, operation=operation)
    raw_files = payload.get("files", [])
    if not isinstance(raw_files, list):
        raise invalid_reply(operation)
    files = [
        file_item(raw, account_id=account_id, operation=operation) for raw in raw_files[:limit]
    ]
    return {
        "files": files,
        "count": len(files),
        "has_more": len(raw_files) > limit or bool(payload.get("nextPageToken")),
    }


def _size(value: object) -> int | None:
    # Drive sends sizes as decimal strings; Google-native files have none.
    if isinstance(value, str) and value.isdigit() and len(value) <= 18:
        return int(value)
    return None
