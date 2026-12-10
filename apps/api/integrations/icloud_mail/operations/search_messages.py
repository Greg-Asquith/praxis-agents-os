# apps/api/integrations/icloud_mail/operations/search_messages.py

"""Search one iCloud Mail folder, newest arrival first, without reading bodies."""

from dataclasses import dataclass
from datetime import date
from typing import Any

from ..client import ICloudMailClient, ImapSession, quote
from ..folders import encode_folder_name
from ..references import message_key
from .utils import (
    addresses,
    fetch_attributes,
    group_fetch,
    has_attachments,
    header_text,
    parse_message,
    untrusted,
    untrusted_addresses,
)

MAX_SEARCH_RESULTS = 25
_HEADER_FIELDS = "FROM TO SUBJECT DATE CONTENT-TYPE"
SUMMARY_ITEMS = f"(UID FLAGS INTERNALDATE RFC822.SIZE BODY.PEEK[HEADER.FIELDS ({_HEADER_FIELDS})])"
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


@dataclass(frozen=True)
class SearchFilters:
    sender: str | None = None
    recipient: str | None = None
    subject: str | None = None
    text: str | None = None
    since: date | None = None
    before: date | None = None
    unread_only: bool = False

    def terms(self) -> list[tuple[str, str]]:
        """The text criteria iCloud matches as case-insensitive substrings (step 0)."""
        pairs = (
            ("FROM", self.sender),
            ("TO", self.recipient),
            ("SUBJECT", self.subject),
            ("TEXT", self.text),
        )
        return [(key, " ".join(value.split())) for key, value in pairs if value and value.strip()]


async def search_messages(
    client: ICloudMailClient,
    *,
    folder: str,
    filters: SearchFilters,
    before_uid: int | None,
    limit: int,
) -> dict[str, Any]:
    def work(session: ImapSession) -> dict[str, Any]:
        return _search(session, folder, filters, before_uid, min(max(limit, 1), MAX_SEARCH_RESULTS))

    return await client.run("search_messages", work)


def search_criteria(
    filters: SearchFilters, before_uid: int | None
) -> tuple[list[str], bytes | None]:
    """Builds UID SEARCH keys; at most one non-ASCII term travels as the closing literal."""
    criteria: list[str] = []
    if before_uid is not None:
        criteria += ["UID", f"1:{before_uid - 1}"]
    if filters.unread_only:
        criteria.append("UNSEEN")
    if filters.since is not None:
        criteria += ["SINCE", _imap_date(filters.since)]
    if filters.before is not None:
        criteria += ["BEFORE", _imap_date(filters.before)]
    literal: bytes | None = None
    for key, value in sorted(filters.terms(), key=lambda pair: not pair[1].isascii()):
        if value.isascii():
            criteria += [key, quote(value)]
        elif literal is None:
            criteria.append(key)
            literal = value.encode()
        else:
            raise ValueError("Only one search term may contain non-ASCII characters")
    return criteria or ["ALL"], literal


def _search(
    session: ImapSession,
    folder: str,
    filters: SearchFilters,
    before_uid: int | None,
    limit: int,
) -> dict[str, Any]:
    uidvalidity = session.examine(encode_folder_name(folder))
    if before_uid is not None and before_uid <= 1:
        return {
            "folder": folder,
            "uidvalidity": uidvalidity,
            "messages": [],
            "next_before_uid": None,
        }
    criteria, literal = search_criteria(filters, before_uid)
    # UIDs rise with arrival, which keeps the cursor stable where SORT by date would not.
    uids = sorted(set(session.uid_search(criteria, literal)), reverse=True)
    page = uids[:limit]
    messages = message_summaries(session, folder, uidvalidity, page) if page else []
    return {
        "folder": folder,
        "uidvalidity": uidvalidity,
        "messages": messages,
        "next_before_uid": page[-1] if len(uids) > limit else None,
    }


def message_summaries(
    session: ImapSession, folder: str, uidvalidity: int, uids: list[int]
) -> list[dict[str, Any]]:
    by_uid: dict[int, dict[str, Any]] = {}
    for attributes, header in group_fetch(session.uid_fetch(uids, SUMMARY_ITEMS)):
        values = fetch_attributes(attributes)
        uid = values["uid"]
        if uid is None or uid not in uids:
            continue
        message = parse_message(header)
        ref = message_key(folder, uidvalidity, uid)
        senders = untrusted_addresses(ref, addresses(message, "from")[:1])
        by_uid[uid] = {
            "uid": uid,
            "subject": untrusted(ref, header_text(message, "subject")),
            "sender": senders[0] if senders else {"name": "", "address": ""},
            "to": untrusted_addresses(ref, addresses(message, "to")),
            "received_at": values["received_at"],
            "unread": values["unread"],
            "has_attachments": has_attachments(message),
            "size_bytes": values["size_bytes"],
        }
    return [by_uid[uid] for uid in uids if uid in by_uid]


def _imap_date(value: date) -> str:
    return f"{value.day:02d}-{_MONTHS[value.month - 1]}-{value.year}"
