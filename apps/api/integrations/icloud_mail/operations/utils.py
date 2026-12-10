# apps/api/integrations/icloud_mail/operations/utils.py

"""Parse IMAP fetch responses and RFC 5322 messages into bounded values."""

import re
from datetime import datetime
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from html.parser import HTMLParser
from typing import Any, cast

from core.exceptions.integration import IntegrationFailureDisposition, IntegrationNotFoundError
from services.agents.runtime.untrusted import UntrustedContent

from ..client import PROVIDER_KEY

MAX_ADDRESSES = 50
_NEW_FETCH = re.compile(rb"^\d+ \(")
_UID = re.compile(rb"\bUID (\d+)")
_FLAGS = re.compile(rb"\bFLAGS \(([^)]*)\)")
_INTERNALDATE = re.compile(rb'\bINTERNALDATE "([^"]+)"')
_SIZE = re.compile(rb"\bRFC822\.SIZE (\d+)")
_PARSER = BytesParser(policy=policy.default)


def group_fetch(data: list[bytes | tuple[bytes, bytes]]) -> list[tuple[bytes, bytes]]:
    """Pairs each message's attribute text with its one literal.

    imaplib splits a FETCH response around the literal, so attributes that follow
    it arrive as a separate bytes item.
    """
    messages: list[list[bytes]] = []
    for item in data:
        if isinstance(item, tuple):
            messages.append([item[0], item[1]])
        elif messages and not _NEW_FETCH.match(item):
            messages[-1][0] += b" " + item
    return [(attributes, literal) for attributes, literal in messages]


def fetch_attributes(attributes: bytes) -> dict[str, Any]:
    uid = _UID.search(attributes)
    flags = _FLAGS.search(attributes)
    received = _INTERNALDATE.search(attributes)
    size = _SIZE.search(attributes)
    return {
        "uid": int(uid.group(1)) if uid else None,
        "unread": b"\\seen" not in (flags.group(1).lower() if flags else b""),
        "received_at": _internal_date(received.group(1).decode()) if received else None,
        "size_bytes": int(size.group(1)) if size else 0,
    }


def parse_message(raw: bytes) -> EmailMessage:
    return cast(EmailMessage, _PARSER.parsebytes(raw))


def addresses(message: EmailMessage, name: str) -> list[dict[str, str]]:
    header = message.get(name)
    if header is None:
        return []
    try:
        parsed = [
            {"name": item.display_name, "address": item.addr_spec}
            for item in getattr(header, "addresses", ())
        ]
    except (IndexError, ValueError):
        parsed = []
    return parsed[:MAX_ADDRESSES] or [{"name": "", "address": str(header)[:320]}]


def header_text(message: EmailMessage, name: str) -> str:
    try:
        return str(message.get(name, ""))
    except (IndexError, ValueError):
        return ""


def has_attachments(message: EmailMessage) -> bool:
    content_type = message.get_content_type()
    return content_type == "multipart/mixed" or message.get_content_maintype() not in {
        "text",
        "multipart",
    }


def part_text(part: EmailMessage) -> str:
    try:
        content = part.get_content()
    except (LookupError, ValueError, AssertionError):
        payload = part.get_payload(decode=True)
        content = payload.decode("utf-8", "replace") if isinstance(payload, bytes) else ""
    return content if isinstance(content, str) else ""


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    return re.sub(r"\n{3,}", "\n\n", "".join(parser.parts)).strip()


def untrusted(source_ref: str, content: str) -> UntrustedContent:
    return UntrustedContent(
        source_kind="icloud_mail_message", source_ref=source_ref, content=content
    )


def untrusted_addresses(source_ref: str, values: list[dict[str, str]]) -> list[dict[str, Any]]:
    return [
        {
            "name": untrusted(source_ref, item["name"]),
            "address": untrusted(source_ref, item["address"]),
        }
        for item in values
    ]


def message_moved(
    operation: str, disposition: IntegrationFailureDisposition | None = None
) -> IntegrationNotFoundError:
    return IntegrationNotFoundError(
        "This message has moved, or its folder was rebuilt. Search for it again.",
        provider_key=PROVIDER_KEY,
        operation=operation,
        failure_disposition=disposition,
        error_code="message_moved",
    )


def _internal_date(value: str) -> str | None:
    try:
        return datetime.strptime(value.strip(), "%d-%b-%Y %H:%M:%S %z").isoformat()
    except ValueError:
        return None


class _TextExtractor(HTMLParser):
    _SKIPPED = frozenset({"script", "style", "head", "title"})
    _BREAKS = frozenset({"br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4", "blockquote"})

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skipping = 0

    def handle_starttag(self, tag: str, _attrs) -> None:
        if tag in self._SKIPPED:
            self._skipping += 1
        elif tag in self._BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIPPED and self._skipping:
            self._skipping -= 1

    def handle_data(self, data: str) -> None:
        if not self._skipping:
            self.parts.append(data)
