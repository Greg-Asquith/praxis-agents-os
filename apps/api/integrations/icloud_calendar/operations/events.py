# apps/api/integrations/icloud_calendar/operations/events.py

"""List and read iCloud events with CalDAV REPORT requests."""

import asyncio
import re
import time
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree.ElementTree import Element
from xml.sax.saxutils import escape

from icalendar import Calendar, Event

from core.exceptions.integration import IntegrationNotFoundError, IntegrationValidationError
from services.agents.runtime.untrusted import UntrustedNode

from ..client import NS, PROVIDER_KEY, ICloudCalendarClient
from .recurrence import Occurrence, describe_rule, expand, find_occurrence, listed

MAX_BODY_CHARS = 20_000
MAX_ATTENDEES = 100
MAX_EXPANSION_SECONDS = 20
PRIVATE_SUBJECT = "Private appointment"
NOT_FOUND_MESSAGE = "That event isn't in your selected iCloud calendars."
# Floating and all-day events match the server's UTC filter at any offset within this.
_OFFSET_PADDING = timedelta(hours=14)
_STATUSES = {"CONFIRMED": "confirmed", "TENTATIVE": "tentative", "CANCELLED": "cancelled"}
_RESPONSES = {
    "ACCEPTED": "accepted",
    "DECLINED": "declined",
    "TENTATIVE": "tentative",
    "DELEGATED": "delegated",
    "NEEDS-ACTION": "needs_action",
}
# RFC 6638 delivery codes that iCloud writes on an attendee as SCHEDULE-STATUS.
_STATUS_CODES = re.compile(r"\d\.\d{1,2}(,\d\.\d{1,2}){0,3}")
_INVITATIONS = {"1": "sent", "2": "delivered", "3": "failed", "5": "failed"}


async def list_events(
    client: ICloudCalendarClient,
    *,
    collection_url: str,
    start: datetime,
    end: datetime,
    zone: tzinfo,
    query: str | None,
    limit: int,
    hide_private: bool,
) -> list[dict[str, Any]]:
    """Returns occurrences overlapping [start, end), in start order, read in `zone`."""
    window = (
        f'<c:time-range start="{_utc(start - _OFFSET_PADDING)}" '
        f'end="{_utc(end + _OFFSET_PADDING)}"/>'
    )
    body = (
        '<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
        "<d:prop><d:getetag/><c:calendar-data/></d:prop><c:filter>"
        f'<c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT">{window}'
        "</c:comp-filter></c:comp-filter></c:filter></c:calendar-query>"
    )
    url, root = await client.report(collection_url, body, operation="list_events")
    needle = (query or "").strip().casefold()

    def expand_all() -> list[dict[str, Any]]:
        deadline = time.monotonic() + MAX_EXPANSION_SECONDS
        events = []
        for href, calendar in _resources(url, root, collection_url):
            if time.monotonic() > deadline:
                raise IntegrationValidationError(
                    "iCloud Calendar returned too much data. Ask for a shorter time window.",
                    provider_key=PROVIDER_KEY,
                    operation="list_events",
                    error_code="response_too_large",
                )
            try:
                occurrences = expand(calendar, start, end, zone)
            except (TypeError, ValueError):
                # One event with an unreadable repeat rule shouldn't hide the rest of the day.
                continue
            for occurrence in occurrences:
                event = event_summary(href, occurrence, zone, hide_private=hide_private)
                if not needle or needle in _searchable(event):
                    events.append(event)
        return events

    # Parsing and repeat rules are CPU work on invitation text, so they stay off the event loop.
    events = await asyncio.to_thread(expand_all)
    events.sort(key=lambda item: (_sort_key(item, zone), item["href"]))
    return events[:limit]


async def read_event(
    client: ICloudCalendarClient,
    *,
    collection_url: str,
    href: str,
    uid: str,
    recurrence_id: str | None,
    zone: tzinfo,
    hide_private: bool,
) -> dict[str, Any]:
    url, root = await client.report(collection_url, multiget_body(href), operation="read_event")

    def find() -> dict[str, Any] | None:
        for found_href, calendar in _resources(url, root, collection_url):
            if found_href != href:
                continue
            try:
                occurrence = find_occurrence(calendar, uid, recurrence_id, zone)
            except (TypeError, ValueError):
                continue
            if occurrence is not None:
                return event_detail(href, occurrence, zone, hide_private=hide_private)
        return None

    event = await asyncio.to_thread(find)
    if event is not None:
        return event
    raise IntegrationNotFoundError(
        NOT_FOUND_MESSAGE, provider_key=PROVIDER_KEY, operation="read_event"
    )


def multiget_body(href: str) -> str:
    return (
        '<c:calendar-multiget xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
        "<d:prop><d:getetag/><c:calendar-data/></d:prop>"
        f"<d:href>{escape(href)}</d:href></c:calendar-multiget>"
    )


def is_event_href(href: str, collection_path: str) -> bool:
    """Checks that an event path names a file directly inside the calendar collection."""
    if urlsplit(href).path != href or "\\" in href:
        return False
    folder, _slash, name = href.rpartition("/")
    return f"{folder}/" == collection_path and unquote(name) not in {"", ".", ".."}


def event_summary(
    href: str, occurrence: Occurrence, zone: tzinfo, *, hide_private: bool
) -> dict[str, Any]:
    component = occurrence.component
    uid = str(component.get("UID", ""))[:500]
    masked = hide_private and _sensitivity(component) != "public"
    all_day = not isinstance(occurrence.start, datetime)
    floating = not all_day and occurrence.start.tzinfo is None
    attendees = listed(component.get("ATTENDEE"))
    organizer = component.get("ORGANIZER")
    return {
        "href": href,
        "uid": uid,
        "recurrence_id": occurrence.recurrence_id,
        "subject": (PRIVATE_SUBJECT if masked else _untrusted(uid, component.get("SUMMARY"), 500)),
        "start": _when(occurrence.start, zone),
        "end": _when(occurrence.end, zone),
        "event_time_zone": None if all_day or floating else _zone_name(occurrence.start),
        "is_all_day": all_day,
        "is_floating": floating,
        "location": _untrusted(uid, None if masked else component.get("LOCATION"), 500),
        "organizer": _person(uid, organizer) if organizer is not None and not masked else None,
        "attendee_count": 0 if masked else len(attendees),
        "is_recurring": occurrence.recurring,
        "status": _STATUSES.get(str(component.get("STATUS", "")).upper(), "confirmed"),
        "sensitivity": _sensitivity(component),
    }


def event_detail(
    href: str, occurrence: Occurrence, zone: tzinfo, *, hide_private: bool
) -> dict[str, Any]:
    result = event_summary(href, occurrence, zone, hide_private=hide_private)
    component = occurrence.component
    uid = result["uid"]
    masked = hide_private and result["sensitivity"] != "public"
    description = "" if masked else str(component.get("DESCRIPTION", ""))
    attendees = [] if masked else listed(component.get("ATTENDEE"))[:MAX_ATTENDEES]
    url = component.get("URL")
    result.update(
        body=_untrusted(uid, description[:MAX_BODY_CHARS]),
        truncated=len(description) > MAX_BODY_CHARS,
        attendees=[
            {
                **_person(uid, attendee),
                "status": _RESPONSES.get(
                    str(attendee.params.get("PARTSTAT", "")).upper(), "needs_action"
                ),
                "invitation": _invitation(
                    status := str(attendee.params.get("SCHEDULE-STATUS", ""))
                ),
                # Codes only: on someone else's invitation the sender wrote this parameter.
                "invitation_code": status if _STATUS_CODES.fullmatch(status) else None,
            }
            for attendee in attendees
        ],
        recurrence_summary=(
            describe_rule(occurrence.series or component) if occurrence.recurring else None
        ),
        url=_untrusted(uid, url) if url and not masked else None,
    )
    return result


def _invitation(schedule_status: str) -> str:
    """Returns what iCloud did with an attendee's invitation; no code means none went."""
    code = schedule_status.split(",")[-1].strip()
    if code == "1.2":
        return "delivered"
    return _INVITATIONS.get(code[:1], "not_sent")


def _resources(url: str, root: Element, collection_url: str) -> list[tuple[str, Calendar]]:
    """Returns each event resource in the calendar that parses as iCalendar."""
    collection_path = urlsplit(collection_url).path
    resources = []
    for response in root.findall("d:response", NS):
        href = urlsplit(urljoin(url, response.findtext("d:href", "", NS).strip())).path
        data = response.findtext(".//c:calendar-data", "", NS)
        if not data or not is_event_href(href, collection_path):
            continue
        try:
            resources.append((href, Calendar.from_ical(data)))
        except ValueError:
            continue
    return resources


def _when(value: date | datetime, zone: tzinfo) -> str:
    if not isinstance(value, datetime):
        return value.isoformat()
    aware = value if value.tzinfo is not None else value.replace(tzinfo=zone)
    return aware.astimezone(zone).isoformat(timespec="seconds")


def _sort_key(event: dict[str, Any], zone: tzinfo) -> datetime:
    if event["is_all_day"]:
        return datetime.combine(date.fromisoformat(event["start"]), datetime.min.time(), zone)
    return datetime.fromisoformat(event["start"])


def _zone_name(value: datetime) -> str:
    key = getattr(value.tzinfo, "key", None)
    return key if isinstance(key, str) else str(value.tzinfo)[:64]


def _sensitivity(component: Event) -> str:
    value = str(component.get("CLASS", "PUBLIC")).upper()
    return {"PRIVATE": "private", "CONFIDENTIAL": "confidential"}.get(value, "public")


def _person(uid: str, value: Any) -> dict[str, UntrustedNode]:
    address = str(value)
    if address.lower().startswith("mailto:"):
        address = address[7:]
    elif address.startswith("/"):
        # iCloud names the account by its principal path, which means nothing to a person.
        address = ""
    params = getattr(value, "params", {})
    return {
        "name": _untrusted(uid, params.get("CN"), 500),
        "address": _untrusted(uid, address, 320),
    }


def _untrusted(uid: str, value: Any, limit: int = MAX_BODY_CHARS) -> UntrustedNode:
    return UntrustedNode(
        source_kind="icloud_event",
        source_ref=uid or "event",
        content=str(value)[:limit] if value is not None else "",
    )


def _searchable(event: dict[str, Any]) -> str:
    parts = [event["subject"], event["location"]]
    return " ".join(
        part.content if isinstance(part, UntrustedNode) else str(part) for part in parts
    ).casefold()


def _utc(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
