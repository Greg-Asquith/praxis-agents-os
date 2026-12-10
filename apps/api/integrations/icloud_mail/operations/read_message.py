# apps/api/integrations/icloud_mail/operations/read_message.py

"""Read one iCloud Mail message with BODY.PEEK, so it stays unread."""

from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any

from core.exceptions.integration import IntegrationNotFoundError

from ..client import ICloudMailClient, ImapSession
from ..folders import encode_folder_name
from ..references import message_key
from .utils import (
    addresses,
    fetch_attributes,
    group_fetch,
    has_attachments,
    header_text,
    html_to_text,
    message_moved,
    parse_message,
    part_text,
    untrusted,
    untrusted_addresses,
)

MAX_BODY_CHARS = 20_000
MAX_MESSAGE_BYTES = 5_000_000
MAX_ATTACHMENTS = 50
TRUNCATION_MARKER = f"\n\n[Message body truncated at {MAX_BODY_CHARS} characters.]"
READ_ITEMS = f"(UID FLAGS INTERNALDATE RFC822.SIZE BODY.PEEK[]<0.{MAX_MESSAGE_BYTES}>)"


@dataclass(frozen=True)
class FetchedMessage:
    message: EmailMessage
    attributes: dict[str, Any]
    # The message was larger than the bytes fetched, so later parts are cut off.
    partial: bool


async def read_message(
    client: ICloudMailClient, *, folder: str, uidvalidity: int, uid: int
) -> dict[str, Any]:
    fetched = await client.run(
        "read_message",
        lambda session: fetch_message(session, folder, uidvalidity, uid, "read_message"),
    )
    return _message_data(fetched, message_key(folder, uidvalidity, uid))


def fetch_message(
    session: ImapSession, folder: str, uidvalidity: int, uid: int, operation: str
) -> FetchedMessage:
    try:
        current = session.examine(encode_folder_name(folder))
    except IntegrationNotFoundError as exc:
        raise message_moved(operation) from exc
    if current != uidvalidity:
        raise message_moved(operation)
    fetched = group_fetch(session.uid_fetch([uid], READ_ITEMS))
    for attributes, raw in fetched:
        values = fetch_attributes(attributes)
        if values["uid"] == uid:
            return FetchedMessage(
                message=parse_message(raw),
                attributes=values,
                partial=values["size_bytes"] > len(raw),
            )
    raise message_moved(operation)


def message_bodies(message: EmailMessage) -> tuple[str | None, str | None]:
    """Returns the message's (plain text, HTML) bodies when it has them."""
    plain = message.get_body(preferencelist=("plain",))
    html = message.get_body(preferencelist=("html",))
    return (
        part_text(plain) if isinstance(plain, EmailMessage) else None,
        part_text(html) if isinstance(html, EmailMessage) else None,
    )


def _message_data(fetched: FetchedMessage, ref: str) -> dict[str, Any]:
    message = fetched.message
    plain, html = message_bodies(message)
    body = plain if plain is not None else html_to_text(html or "")
    truncated = len(body) > MAX_BODY_CHARS
    if truncated:
        body = f"{body[:MAX_BODY_CHARS]}{TRUNCATION_MARKER}"
    senders = untrusted_addresses(ref, addresses(message, "from")[:1])
    return {
        "subject": untrusted(ref, header_text(message, "subject")),
        "sender": senders[0] if senders else {"name": "", "address": ""},
        "to": untrusted_addresses(ref, addresses(message, "to")),
        "cc": untrusted_addresses(ref, addresses(message, "cc")),
        "received_at": fetched.attributes["received_at"],
        "unread": fetched.attributes["unread"],
        "has_attachments": has_attachments(message),
        "size_bytes": fetched.attributes["size_bytes"],
        "body": untrusted(ref, body),
        "truncated": truncated or fetched.partial,
        "attachments": _attachments(message, ref, partial=fetched.partial),
    }


def _attachments(message: EmailMessage, ref: str, *, partial: bool) -> list[dict[str, Any]]:
    if not message.is_multipart():
        return []
    items: list[dict[str, Any]] = []
    for part in message.iter_attachments():
        if len(items) == MAX_ATTACHMENTS:
            break
        payload = None if partial else part.get_payload(decode=True)
        items.append(
            {
                "name": untrusted(ref, part.get_filename() or "Unnamed attachment"),
                "content_type": part.get_content_type(),
                "size_bytes": len(payload) if isinstance(payload, bytes) else None,
                "is_inline": part.get_content_disposition() == "inline",
            }
        )
    return items
