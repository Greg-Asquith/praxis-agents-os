# apps/api/integrations/icloud_calendar/operations/writes.py

"""Builds iCalendar for approved writes and sends each as one conditional CalDAV request.

The account organises the events Praxis creates with attendees, so iCloud sends the
invitations, updates, and cancellations itself (CalDAV scheduling, RFC 6638).
"""

import asyncio
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Any
from urllib.parse import urljoin, urlsplit

from icalendar import Calendar, Event, vCalAddress

from core.exceptions.integration import (
    IntegrationFailureDisposition,
    IntegrationNotFoundError,
    IntegrationValidationError,
)

from ..client import NS, PROVIDER_KEY, ICloudCalendarClient
from .events import NOT_FOUND_MESSAGE, multiget_body
from .recurrence import find_occurrence, listed, parse_slot, slot_key

PRODID = "-//Praxis Agents//iCloud Calendar//EN"
NOT_ORGANIZER_MESSAGE = (
    "Only the organiser can change or cancel this meeting. Ask them, or decline it in "
    "Apple Calendar."
)


@dataclass
class CalendarWriteState:
    """Retains the event a write targeted or created if the request fails or is cancelled."""

    action: str
    href: str | None = None
    uid: str | None = None
    recurrence_id: str | None = None
    applied: bool = False


@dataclass(frozen=True)
class EventFields:
    """The values a write sets. None leaves a field as it is; "" clears text."""

    subject: str | None = None
    # A date for an all-day event, else a datetime in the event's zone. The end is exclusive.
    start: date | datetime | None = None
    end: date | datetime | None = None
    attendees: list[str] | None = None
    description: str | None = None
    location: str | None = None


@dataclass(frozen=True)
class Account:
    """How iCloud names the account: email addresses and the paths of its principal.

    iCloud rewrites the organiser of a saved event to the account's principal path, such
    as `/aMTg.../principal/`, so an email address alone can't recognise the account.
    """

    # Apple's preferred address first; it organises new meetings.
    addresses: tuple[str, ...]
    identities: frozenset[str]

    def is_self(self, value: Any) -> bool:
        return identity(str(value)) in self.identities


def identity(value: str) -> str:
    """Normalises one calendar user address, so iCloud's spellings of one person match."""
    text = value.strip()
    if text.lower().startswith("mailto:"):
        return f"mailto:{text[7:].casefold()}"
    if text.startswith(("/", "https://")):
        # Principal paths are case-sensitive, so only the host and trailing slash go.
        return f"{urlsplit(text).path.rstrip('/')}/"
    return text.casefold()


@dataclass(frozen=True)
class StoredEvent:
    calendar: Calendar
    etag: str


async def read_stored_event(
    client: ICloudCalendarClient, *, collection_url: str, href: str, operation: str
) -> StoredEvent:
    """Returns the whole event resource and the ETag that a conditional write names."""
    url, root = await client.report(collection_url, multiget_body(href), operation=operation)
    for response in root.findall("d:response", NS):
        found = urlsplit(urljoin(url, response.findtext("d:href", "", NS).strip())).path
        etag = response.findtext(".//d:getetag", "", NS).strip()
        data = response.findtext(".//c:calendar-data", "", NS)
        if found != href or not etag or not data:
            continue
        try:
            # Parsing is CPU work on invitation text, so it stays off the event loop.
            return StoredEvent(await asyncio.to_thread(Calendar.from_ical, data), etag)
        except ValueError:
            break
    raise event_missing(operation)


def new_event(*, uid: str, fields: EventFields, account: Account, now: datetime) -> str:
    """Returns the iCalendar text for a new single event."""
    event = Event()
    event.add("uid", uid)
    event.add("created", now)
    event.add("sequence", 0)
    apply_fields(event, fields, account=account, now=now)
    calendar = Calendar()
    calendar.add("prodid", PRODID)
    calendar.add("version", "2.0")
    calendar.add_component(event)
    return _serialize(calendar)


def changed_event(
    stored: StoredEvent,
    *,
    uid: str,
    recurrence_id: str | None,
    fields: EventFields,
    account: Account,
    zone: tzinfo,
    now: datetime,
) -> str:
    """Returns the resource with one event, or one occurrence of a series, changed.

    Changing an occurrence writes a moved copy of it, which leaves the rest of the series
    and its repeat rule as they are.
    """
    component = _target(stored.calendar, uid, recurrence_id, zone)
    if not isinstance(component.get("DTSTART").dt, datetime) and fields.start is not None:
        # An all-day event stays all day; a move keeps the days the approver saw.
        fields = _as_days(fields)
    if organised_elsewhere(component, account):
        raise not_organizer("update_event")
    apply_fields(component, fields, account=account, now=now)
    _next_sequence(component)
    return _serialize(stored.calendar)


def cancelled_event(
    stored: StoredEvent, *, uid: str, recurrence_id: str | None, zone: tzinfo, now: datetime
) -> str | None:
    """Returns the resource without one occurrence, or None when the whole resource goes."""
    components = [item for item in stored.calendar.walk("VEVENT") if str(item.get("UID")) == uid]
    master = next((item for item in components if item.get("RECURRENCE-ID") is None), None)
    if recurrence_id is None or master is None:
        return None
    for item in components:
        moved = item.get("RECURRENCE-ID")
        if moved is not None and slot_key(moved.dt, zone) == recurrence_id:
            stored.calendar.subcomponents.remove(item)
    master.add("exdate", _slot_value(master, recurrence_id, zone, operation="cancel_event"))
    _stamp(master, now)
    _next_sequence(master)
    return _serialize(stored.calendar)


def cancel_target(stored: StoredEvent, *, uid: str, recurrence_id: str | None, zone: tzinfo):
    """Returns the event or occurrence a cancellation removes."""
    occurrence = find_occurrence(stored.calendar, uid, recurrence_id, zone)
    if occurrence is None:
        raise event_missing("cancel_event")
    return occurrence.component


def apply_fields(component: Event, fields: EventFields, *, account: Account, now: datetime):
    for key, value in (
        ("SUMMARY", fields.subject),
        ("LOCATION", fields.location),
        ("DESCRIPTION", fields.description),
    ):
        if value is not None:
            _replace(component, key, value or None)
    if fields.start is not None and fields.end is not None:
        _replace(component, "DURATION", None)
        _replace(component, "DTSTART", fields.start)
        _replace(component, "DTEND", fields.end)
    if fields.attendees is not None:
        _set_attendees(component, fields.attendees, account)
    _stamp(component, now)


def invitees(component: Event, account: Account) -> list[str]:
    """Returns the attendees other than the account itself."""
    attendees = listed(component.get("ATTENDEE"))
    return [_address(item) for item in attendees if not account.is_self(item)]


def organised_elsewhere(component: Event, account: Account) -> bool:
    """Says whether someone other than the account organises this meeting."""
    organizer = component.get("ORGANIZER")
    return organizer is not None and not account.is_self(organizer)


async def create_event(
    client: ICloudCalendarClient, *, state: CalendarWriteState, url: str, ics: str
) -> None:
    try:
        await client.write(
            "PUT", url, operation="create_event", content=ics, condition={"If-None-Match": "*"}
        )
    except IntegrationValidationError as exc:
        # The UID belongs to this approved call, so an existing resource is this call's own.
        if exc.error_code != "event_changed":
            raise
    state.applied = True


async def save_event(
    client: ICloudCalendarClient,
    *,
    state: CalendarWriteState,
    url: str,
    ics: str,
    etag: str,
    operation: str,
) -> None:
    await client.write("PUT", url, operation=operation, content=ics, condition={"If-Match": etag})
    state.applied = True


async def delete_event(
    client: ICloudCalendarClient, *, state: CalendarWriteState, url: str, etag: str
) -> None:
    try:
        await client.write("DELETE", url, operation="cancel_event", condition={"If-Match": etag})
    except IntegrationNotFoundError as exc:
        # Already gone, which is what the approver asked for.
        if exc.error_code != "event_missing":
            raise
    state.applied = True


def event_missing(operation: str) -> IntegrationNotFoundError:
    return IntegrationNotFoundError(
        f"{NOT_FOUND_MESSAGE} List events to find it again.",
        provider_key=PROVIDER_KEY,
        operation=operation,
        failure_disposition=IntegrationFailureDisposition.NOT_DISPATCHED,
        error_code="event_missing",
    )


def _target(calendar: Calendar, uid: str, recurrence_id: str | None, zone: tzinfo) -> Event:
    occurrence = find_occurrence(calendar, uid, recurrence_id, zone)
    if occurrence is None:
        raise event_missing("update_event")
    if recurrence_id is None or occurrence.component.get("RECURRENCE-ID") is not None:
        return occurrence.component
    master = occurrence.component
    moved = Event.from_ical(master.to_ical())
    for key in ("RRULE", "RDATE", "EXDATE", "DTSTART", "DTEND", "DURATION"):
        _replace(moved, key, None)
    moved.add("recurrence-id", _slot_value(master, recurrence_id, zone, operation="update_event"))
    moved.add("dtstart", occurrence.start)
    moved.add("dtend", occurrence.end)
    calendar.add_component(moved)
    return moved


def _slot_value(master: Event, recurrence_id: str, zone: tzinfo, *, operation: str) -> Any:
    """Returns the occurrence's original start in the form its series' DTSTART uses."""
    slot = parse_slot(recurrence_id)
    first = master.get("DTSTART").dt
    if slot is None:
        raise event_missing(operation)
    if not isinstance(slot, datetime) or not isinstance(first, datetime):
        return slot if not isinstance(slot, datetime) else slot.date()
    if first.tzinfo is None:
        return slot.astimezone(zone).replace(tzinfo=None)
    return slot.astimezone(first.tzinfo)


def _as_days(fields: EventFields) -> EventFields:
    start, end = fields.start, fields.end
    first = start.date() if isinstance(start, datetime) else start
    last = end.date() if isinstance(end, datetime) else end
    if first is None or last is None:
        return fields
    return EventFields(
        subject=fields.subject,
        start=first,
        end=last if last > first else first + timedelta(days=1),
        attendees=fields.attendees,
        description=fields.description,
        location=fields.location,
    )


def _set_attendees(component: Event, attendees: list[str], account: Account) -> None:
    """Replaces the invitees, keeping each kept person's response and the account's own entry."""
    current = listed(component.get("ATTENDEE"))
    kept = {identity(str(item)): item for item in current}
    _replace(component, "ATTENDEE", None)
    if not attendees:
        _replace(component, "ORGANIZER", None)
        return
    if component.get("ORGANIZER") is None:
        if not account.addresses:
            raise IntegrationValidationError(
                "iCloud didn't say which address sends your invitations. Refresh iCloud "
                "Calendar in Integrations.",
                provider_key=PROVIDER_KEY,
                operation="write_event",
                failure_disposition=IntegrationFailureDisposition.NOT_DISPATCHED,
                error_code="no_organizer_address",
            )
        component.add("organizer", vCalAddress(f"mailto:{account.addresses[0]}"))
    for item in current:
        if account.is_self(item):
            component.add("attendee", item)
    for address in attendees:
        if not account.is_self(address):
            key = identity(f"mailto:{address}")
            component.add("attendee", kept.get(key) or _invitee(address))


def _invitee(address: str) -> vCalAddress:
    attendee = vCalAddress(f"mailto:{address}")
    # Apple's own calendar apps name the invitee and repeat the address as EMAIL.
    attendee.params["CN"] = address
    attendee.params["EMAIL"] = address
    attendee.params["CUTYPE"] = "INDIVIDUAL"
    attendee.params["ROLE"] = "REQ-PARTICIPANT"
    attendee.params["PARTSTAT"] = "NEEDS-ACTION"
    attendee.params["RSVP"] = "TRUE"
    return attendee


def _address(value: Any) -> str:
    text = str(value).strip()
    return text[7:] if text.lower().startswith("mailto:") else text


def _replace(component: Event, key: str, value: Any) -> None:
    if key in component:
        del component[key]
    if value is not None:
        component.add(key, value)


def _stamp(component: Event, now: datetime) -> None:
    _replace(component, "DTSTAMP", now.astimezone(UTC))
    _replace(component, "LAST-MODIFIED", now.astimezone(UTC))


def _next_sequence(component: Event) -> None:
    try:
        sequence = int(component.get("SEQUENCE", 0))
    except (TypeError, ValueError):
        sequence = 0
    _replace(component, "SEQUENCE", sequence + 1)


def _serialize(calendar: Calendar) -> str:
    # RFC 5545 needs a VTIMEZONE for each TZID the event names.
    calendar.add_missing_timezones()
    return calendar.to_ical().decode()


def not_organizer(operation: str) -> IntegrationValidationError:
    return IntegrationValidationError(
        NOT_ORGANIZER_MESSAGE,
        provider_key=PROVIDER_KEY,
        operation=operation,
        failure_disposition=IntegrationFailureDisposition.NOT_DISPATCHED,
        error_code="not_organizer",
    )
