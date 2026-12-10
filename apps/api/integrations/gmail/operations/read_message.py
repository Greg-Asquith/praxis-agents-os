# apps/api/integrations/gmail/operations/read_message.py

"""Read and decode one Gmail message."""

from html.parser import HTMLParser
from typing import Any

from integrations.gmail.client import GmailClient
from integrations.gmail.operations.utils import (
    addresses,
    attachments,
    extract_headers,
    find_body_part,
    message_fields,
    untrusted,
)
from services.integrations.http import IntegrationRequestPolicy

MAX_BODY_CHARS = 50_000
TRUNCATION_MARKER = "\n\n[Message body truncated at 50000 characters.]"


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


async def read_message(client: GmailClient, *, message_id: str) -> dict[str, Any]:
    payload = await client.get(
        f"users/me/messages/{message_id}",
        operation="read_message",
        policy=IntegrationRequestPolicy.READ,
        params={"format": "full"},
    )
    content = payload.get("payload") if isinstance(payload, dict) else None
    body = _extract_body(content)
    truncated = len(body) > MAX_BODY_CHARS
    if truncated:
        body = f"{body[:MAX_BODY_CHARS]}{TRUNCATION_MARKER}"
    return message_fields(message_id, payload) | {
        "cc": addresses(message_id, extract_headers(payload).get("cc", "")),
        "body": untrusted(message_id, body),
        "truncated": truncated,
        "attachments": attachments(message_id, content),
    }


def _extract_body(payload: Any) -> str:
    plain = find_body_part(payload, "text/plain")
    if plain is not None:
        return plain
    html = find_body_part(payload, "text/html")
    if html is None:
        return ""
    parser = _TextExtractor()
    parser.feed(html)
    return "".join(parser.parts)
