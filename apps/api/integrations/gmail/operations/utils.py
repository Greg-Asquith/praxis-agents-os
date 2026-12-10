# apps/api/integrations/gmail/operations/utils.py

"""Parse Gmail message payloads into bounded values."""

from datetime import UTC, datetime
from email.utils import getaddresses
from typing import Any

from services.agents.runtime.untrusted import UntrustedContent
from utils.decode import decode_base64url

MAX_ADDRESSES = 50
MAX_ATTACHMENTS = 50


def find_body_part(part: Any, media_type: str) -> str | None:
    if not isinstance(part, dict):
        return None
    if part.get("mimeType") == media_type:
        body = part.get("body")
        data = body.get("data") if isinstance(body, dict) else None
        if isinstance(data, str):
            return decode_base64url(data)
    children = part.get("parts")
    if isinstance(children, list):
        for child in children:
            value = find_body_part(child, media_type)
            if value is not None:
                return value
    return None


def extract_headers(payload: Any) -> dict[str, str]:
    if not isinstance(payload, dict):
        return {}
    message_payload = payload.get("payload")
    raw_headers = message_payload.get("headers") if isinstance(message_payload, dict) else None
    if not isinstance(raw_headers, list):
        return {}
    return {
        str(item.get("name", "")).lower(): str(item.get("value", ""))
        for item in raw_headers
        if isinstance(item, dict) and item.get("name")
    }


def untrusted(message_id: str, content: str) -> UntrustedContent:
    return UntrustedContent(source_kind="gmail_message", source_ref=message_id, content=content)


def addresses(message_id: str, header: str) -> list[dict[str, UntrustedContent]]:
    parsed = [pair for pair in getaddresses([header]) if pair[1]][:MAX_ADDRESSES]
    if not parsed and header.strip():
        parsed = [("", header[:320])]
    return [
        {"name": untrusted(message_id, name), "address": untrusted(message_id, address)}
        for name, address in parsed
    ]


def message_fields(message_id: str, payload: Any) -> dict[str, Any]:
    """Returns the fields search and read share."""
    headers = extract_headers(payload)
    labels = payload.get("labelIds") if isinstance(payload, dict) else None
    senders = addresses(message_id, headers.get("from", ""))
    return {
        "message_id": message_id,
        "subject": untrusted(message_id, headers.get("subject", "")),
        "sender": senders[0] if senders else {"name": "", "address": ""},
        "to": addresses(message_id, headers.get("to", "")),
        "received_at": _received_at(payload),
        "unread": isinstance(labels, list) and "UNREAD" in labels,
    }


def attachments(message_id: str, part: Any) -> list[dict[str, Any]]:
    """Lists the named parts of a full message payload."""
    if not isinstance(part, dict):
        return []
    items: list[dict[str, Any]] = []
    filename = part.get("filename")
    if isinstance(filename, str) and filename:
        body = part.get("body")
        size = body.get("size") if isinstance(body, dict) else None
        disposition = next(
            (
                str(header.get("value", ""))
                for header in part.get("headers") or ()
                if isinstance(header, dict)
                and str(header.get("name", "")).lower() == "content-disposition"
            ),
            "",
        )
        items.append(
            {
                "name": untrusted(message_id, filename),
                "content_type": str(part.get("mimeType", ""))[:255],
                "size_bytes": size if isinstance(size, int) and size >= 0 else None,
                "is_inline": disposition.strip().lower().startswith("inline"),
            }
        )
    for child in part.get("parts") or ():
        items.extend(attachments(message_id, child))
    return items[:MAX_ATTACHMENTS]


def _received_at(payload: Any) -> str | None:
    try:
        millis = int(payload["internalDate"])
        return datetime.fromtimestamp(millis / 1000, UTC).isoformat()
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return None
