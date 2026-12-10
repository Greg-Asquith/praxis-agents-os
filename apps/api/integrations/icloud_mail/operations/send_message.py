# apps/api/integrations/icloud_mail/operations/send_message.py

"""Compose iCloud Mail sends and replies, and read what a reply needs from the original."""

import re
from dataclasses import dataclass, field
from datetime import datetime
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime

from core.exceptions.integration import IntegrationFailureDisposition, IntegrationValidationError
from services.integrations.email_addresses import is_address
from services.integrations.outgoing_email import set_html_body

from ..client import PROVIDER_KEY, ICloudMailClient, ImapSession
from ..folders import encode_folder_name
from .utils import (
    addresses,
    fetch_attributes,
    group_fetch,
    header_text,
    message_moved,
    parse_message,
)

MAX_RECIPIENTS = 100
_REPLY_ITEMS = "(UID BODY.PEEK[HEADER.FIELDS (FROM REPLY-TO TO CC SUBJECT MESSAGE-ID REFERENCES)])"
MESSAGE_ID = re.compile(r"<[^<>\s]{1,250}>")
# RFC 5322 suggests trimming long References; the first and latest keep the thread.
_MAX_REFERENCES = 10
_REPLY_PREFIX = re.compile(r"^\s*re\s*:", re.IGNORECASE)
# The client doesn't ask for 8BITMIME, so non-ASCII bodies go as quoted-printable or base64.
_SMTP_POLICY = policy.SMTP.clone(cte_type="7bit")


@dataclass(frozen=True)
class OutgoingMail:
    to: list[str]
    subject: str
    body_html: str
    cc: list[str] = field(default_factory=list)
    bcc: list[str] = field(default_factory=list)
    in_reply_to: str | None = None
    references: list[str] = field(default_factory=list)

    @property
    def recipients(self) -> list[str]:
        return [*self.to, *self.cc, *self.bcc]


@dataclass(frozen=True)
class Original:
    """The headers a reply needs, read without marking the message as read."""

    reply_to: list[str]
    sender: list[str]
    to: list[str]
    cc: list[str]
    subject: str
    message_id: str | None
    references: list[str]


def build_message(
    mail: OutgoingMail, *, sender: str, message_id: str, now: datetime, keep_bcc: bool = False
) -> EmailMessage:
    """Returns the MIME message; only a draft or Sent copy keeps Bcc, never the one sent."""
    message = EmailMessage(policy=_SMTP_POLICY)
    message["From"] = sender
    if mail.to:
        message["To"] = ", ".join(mail.to)
    if mail.cc:
        message["Cc"] = ", ".join(mail.cc)
    if keep_bcc and mail.bcc:
        message["Bcc"] = ", ".join(mail.bcc)
    message["Subject"] = mail.subject
    message["Date"] = format_datetime(now)
    message["Message-ID"] = message_id
    if mail.in_reply_to:
        message["In-Reply-To"] = mail.in_reply_to
        message["References"] = " ".join(mail.references)
    set_html_body(message, mail.body_html)
    return message


async def read_original(
    client: ICloudMailClient, *, folder: str, uidvalidity: int, uid: int
) -> Original:
    return await client.run(
        "reply_to_message", lambda session: _read_original(session, folder, uidvalidity, uid)
    )


def reply_recipients(
    original: Original, account: str, *, reply_all: bool
) -> tuple[list[str], list[str]]:
    """Returns (to, cc) for a reply, leaving out the account's own address."""
    own = account.casefold()
    primary = original.reply_to or original.sender
    if all(address.casefold() == own for address in primary):
        # A reply to the account's own sent message goes back to its recipients.
        primary = original.to
    to = _unique(primary, exclude={own})
    cc = _unique([*original.to, *original.cc], exclude={own, *(a.casefold() for a in to)})
    if not reply_all:
        cc = []
    if not to:
        to, cc = cc, []
    if not to:
        raise IntegrationValidationError(
            "This message has no one to reply to. Send a new email instead.",
            provider_key=PROVIDER_KEY,
            operation="reply_to_message",
            failure_disposition=IntegrationFailureDisposition.NOT_DISPATCHED,
            error_code="no_reply_recipients",
        )
    return to[:MAX_RECIPIENTS], cc[:MAX_RECIPIENTS]


def reply_subject(subject: str) -> str:
    line = " ".join(subject.split())[:900]
    return line if _REPLY_PREFIX.match(line) else f"Re: {line}".rstrip()


def reply_threading(original: Original) -> tuple[str | None, list[str]]:
    """Returns In-Reply-To and References, or nothing when the original has no Message-ID."""
    if original.message_id is None:
        return None, []
    chain = [*original.references, original.message_id]
    if len(chain) > _MAX_REFERENCES:
        chain = [chain[0], *chain[-(_MAX_REFERENCES - 1) :]]
    return original.message_id, chain


def _read_original(session: ImapSession, folder: str, uidvalidity: int, uid: int) -> Original:
    if session.examine(encode_folder_name(folder)) != uidvalidity:
        raise message_moved("reply_to_message")
    for attributes, header in group_fetch(session.uid_fetch([uid], _REPLY_ITEMS)):
        if fetch_attributes(attributes)["uid"] != uid:
            continue
        message = parse_message(header)
        ids = MESSAGE_ID.findall(header_text(message, "message-id"))
        return Original(
            reply_to=plain_addresses(message, "reply-to"),
            sender=plain_addresses(message, "from"),
            to=plain_addresses(message, "to"),
            cc=plain_addresses(message, "cc"),
            subject=header_text(message, "subject"),
            message_id=ids[0] if ids else None,
            references=MESSAGE_ID.findall(header_text(message, "references")),
        )
    raise message_moved("reply_to_message")


def plain_addresses(message: EmailMessage, name: str) -> list[str]:
    # Sender-written headers can hold anything; only well-formed addresses become recipients.
    return [item["address"] for item in addresses(message, name) if is_address(item["address"])]


def _unique(values: list[str], *, exclude: set[str]) -> list[str]:
    seen = set(exclude)
    result: list[str] = []
    for value in values:
        if value.casefold() not in seen:
            seen.add(value.casefold())
            result.append(value)
    return result
