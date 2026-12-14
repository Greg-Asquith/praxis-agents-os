# apps/api/integrations/google_drive/operations/read_file.py

"""Reads one file as Google's text, bounded without splitting a character or a line."""

import re
from typing import Any

from core.exceptions.integration import IntegrationValidationError
from services.integrations.mcp import McpClient

from ..client import PROVIDER_KEY, call_drive_tool
from .utils import invalid_reply, payload_object, untrusted, view_url

MAX_TEXT_BYTES = 65_536
MAX_COMMENT_THREADS = 50
MAX_REPLIES = 10
MAX_POST_CHARS = 2_000
# A cut within this many bytes of the cap moves back to the last line break, so a table
# row or paragraph is never split.
_LINE_SEARCH_BYTES = 8_192
_POST_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


async def read_file(client: McpClient, *, file_id: str, include_comments: bool) -> dict[str, Any]:
    payload = payload_object(
        await call_drive_tool(
            client,
            "read_file_content",
            {"fileId": file_id, "includeComments": include_comments},
            operation="read_file",
        ),
        operation="read_file",
    )
    if payload.get("textFormattingNotSupported") is True:
        raise unsupported_file_error()
    content = payload.get("fileContent", "")
    if not isinstance(content, str):
        raise invalid_reply("read_file")
    text, truncated = bounded_text(content)
    return {
        "name": untrusted(file_id, payload.get("title")),
        "web_url": view_url(payload.get("viewUrl")),
        "text": untrusted(file_id, text, MAX_TEXT_BYTES),
        "truncated": truncated,
        "total_bytes": len(content.encode()),
        "comments": _comments(payload.get("commentThreads"), file_id=file_id)
        if include_comments
        else None,
    }


def bounded_text(content: str, limit: int = MAX_TEXT_BYTES) -> tuple[str, bool]:
    """Returns at most `limit` UTF-8 bytes of whole characters, ending at a line break if near."""
    encoded = content.encode()
    if len(encoded) <= limit:
        return content, False
    window = encoded[:limit]
    line_end = window.rfind(b"\n", limit - _LINE_SEARCH_BYTES)
    if line_end != -1:
        window = window[: line_end + 1]
    return window.decode(errors="ignore"), True


def unsupported_file_error() -> IntegrationValidationError:
    return IntegrationValidationError(
        "Google Drive can't return this type of file as text. Save it with "
        "google_drive_save_to_files to work with its content.",
        provider_key=PROVIDER_KEY,
        operation="read_file",
        error_code="unsupported_file_type",
    )


def _comments(value: Any, *, file_id: str) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    threads = []
    for raw in value[:MAX_COMMENT_THREADS]:
        if not isinstance(raw, dict) or not isinstance(raw.get("headPost"), dict):
            continue
        replies = raw.get("replies") if isinstance(raw.get("replies"), list) else []
        threads.append(
            {
                **_post(raw["headPost"], file_id=file_id),
                "resolved": raw.get("status") == "RESOLVED",
                "replies": [
                    _post(reply, file_id=file_id)
                    for reply in replies[:MAX_REPLIES]
                    if isinstance(reply, dict)
                ],
            }
        )
    return threads


def _post(raw: dict[str, Any], *, file_id: str) -> dict[str, Any]:
    post_id = raw.get("postId")
    return {
        "id": post_id if isinstance(post_id, str) and _POST_ID.fullmatch(post_id) else None,
        "author": untrusted(file_id, raw.get("authorName"), 320),
        "text": untrusted(file_id, raw.get("content"), MAX_POST_CHARS),
    }
