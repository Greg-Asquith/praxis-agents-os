# apps/api/integrations/icloud_calendar/operations/recurrence.py

"""Expand iCalendar events into the occurrences that overlap a time window.

A series is one `VEVENT` with `RRULE` or `RDATE`, plus one `VEVENT` per moved
occurrence that shares its `UID` and names the slot it replaces in
`RECURRENCE-ID`. Slots match on UTC, because iCloud writes some
`RECURRENCE-ID` values with `TZID` and others in UTC.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any

from dateutil.rrule import rruleset, rrulestr
from icalendar import Calendar, Event

# Counts every start generated from the first one. A daily series reaches a window 130 years
# after it starts.
MAX_GENERATED_STARTS = 50_000
_WEEKDAYS = {
    "MO": "Monday",
    "TU": "Tuesday",
    "WE": "Wednesday",
    "TH": "Thursday",
    "FR": "Friday",
    "SA": "Saturday",
    "SU": "Sunday",
}
_UNITS = {"DAILY": "day", "WEEKLY": "week", "MONTHLY": "month", "YEARLY": "year"}

# A date is all day; a naive datetime is floating, read in the zone the caller passes.
type When = date | datetime


@dataclass(frozen=True)
class Occurrence:
    component: Event
    start: When
    end: When
    recurrence_id: str | None
    recurring: bool
    # The series this occurrence belongs to, which a moved occurrence doesn't repeat.
    series: Event | None = None


def expand(calendar: Calendar, start: datetime, end: datetime, zone: tzinfo) -> list[Occurrence]:
    """Returns every occurrence overlapping [start, end), sorted by start."""
    found: list[Occurrence] = []
    for components in _by_uid(calendar).values():
        masters, overrides = _split(components, zone)
        recurring = bool(overrides) or any(_has_rule(master) for master in masters)
        master = masters[0] if masters else None
        found.extend(_occurrence(component, key, master) for key, component in overrides.items())
        if master is not None:
            duration = _duration(master)
            for value in _starts(master, start, end, zone, duration):
                key = slot_key(value, zone) if recurring else None
                if key not in overrides:
                    end_value = _plus(value, duration)
                    found.append(Occurrence(master, value, end_value, key, recurring, master))
    hits = [item for item in found if overlaps(item, start, end, zone)]
    return sorted(hits, key=lambda item: absolute(item.start, zone))


def find_occurrence(
    calendar: Calendar, uid: str, recurrence_id: str | None, zone: tzinfo
) -> Occurrence | None:
    """Returns one occurrence by its slot, or the event or whole series without one."""
    components = _by_uid(calendar).get(uid)
    if not components:
        return None
    masters, overrides = _split(components, zone)
    recurring = bool(overrides) or any(_has_rule(master) for master in masters)
    master = masters[0] if masters else None
    if recurrence_id is None:
        if master is None:
            return None
        end_value = _plus(_start(master), _duration(master))
        return Occurrence(master, _start(master), end_value, None, recurring, master)
    if recurrence_id in overrides:
        return _occurrence(overrides[recurrence_id], recurrence_id, master)
    slot = _parse_slot(recurrence_id)
    if master is None or slot is None:
        return None
    window_start = absolute(slot, zone) - timedelta(days=1)
    window_end = absolute(slot, zone) + timedelta(days=1)
    duration = _duration(master)
    for value in _starts(master, window_start, window_end, zone, duration):
        if slot_key(value, zone) == recurrence_id:
            return Occurrence(master, value, _plus(value, duration), recurrence_id, True, master)
    return None


def describe_rule(component: Event) -> str | None:
    """Returns the series' repeat rule in words, such as "Every 2 weeks on Monday"."""
    rules = component.get("RRULE")
    rule = rules[0] if isinstance(rules, list) else rules
    if rule is None:
        return "Repeats on set dates" if component.get("RDATE") is not None else None
    freq = _first(rule.get("FREQ"))
    unit = _UNITS.get(str(freq))
    if unit is None:
        return "Repeats"
    interval = int(_first(rule.get("INTERVAL")) or 1)
    text = f"Every {interval} {unit}s" if interval > 1 else f"Every {unit}"
    days = [_WEEKDAYS.get(str(day)[-2:], "") for day in rule.get("BYDAY", [])]
    if days and all(days):
        text += " on " + ", ".join(days)
    count = _first(rule.get("COUNT"))
    until = _first(rule.get("UNTIL"))
    if count:
        text += f", {int(count)} times"
    elif isinstance(until, date):
        text += f", until {(until.date() if isinstance(until, datetime) else until).isoformat()}"
    return text


def slot_key(value: When, zone: tzinfo) -> str:
    """Names an occurrence slot in UTC, or by date for an all-day series."""
    if not isinstance(value, datetime):
        return value.strftime("%Y%m%d")
    return absolute(value, zone).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def absolute(value: When, zone: tzinfo) -> datetime:
    if not isinstance(value, datetime):
        return datetime.combine(value, time(), zone)
    return value if value.tzinfo is not None else value.replace(tzinfo=zone)


def overlaps(item: Occurrence, start: datetime, end: datetime, zone: tzinfo) -> bool:
    item_start = absolute(item.start, zone)
    item_end = absolute(item.end, zone)
    return item_start < end and (item_end > start or item_start == start)


def _by_uid(calendar: Calendar) -> dict[str, list[Event]]:
    grouped: dict[str, list[Event]] = defaultdict(list)
    for component in calendar.walk("VEVENT"):
        if component.get("DTSTART") is not None:
            grouped[str(component.get("UID", ""))].append(component)
    return grouped


def _split(components: list[Event], zone: tzinfo) -> tuple[list[Event], dict[str, Event]]:
    masters = [item for item in components if item.get("RECURRENCE-ID") is None]
    overrides = {
        slot_key(item.get("RECURRENCE-ID").dt, zone): item
        for item in components
        if item.get("RECURRENCE-ID") is not None
    }
    return masters, overrides


def _occurrence(component: Event, key: str, master: Event | None) -> Occurrence:
    value = _start(component)
    end_value = _plus(value, _duration(component))
    return Occurrence(component, value, end_value, key, True, master)


def _start(component: Event) -> When:
    return component.get("DTSTART").dt


def _has_rule(component: Event) -> bool:
    return component.get("RRULE") is not None or component.get("RDATE") is not None


def _duration(component: Event) -> timedelta:
    start = _start(component)
    end = component.get("DTEND")
    if end is not None and type(end.dt) is type(start):
        try:
            return max(end.dt - start, timedelta(0))
        except TypeError:
            pass
    duration = component.get("DURATION")
    if duration is not None and isinstance(duration.dt, timedelta):
        return max(duration.dt, timedelta(0))
    return timedelta(0) if isinstance(start, datetime) else timedelta(days=1)


def _plus(value: When, duration: timedelta) -> When:
    if isinstance(value, datetime):
        return value + duration
    return value + timedelta(days=max(duration.days, 1))


def _starts(
    master: Event, start: datetime, end: datetime, zone: tzinfo, duration: timedelta
) -> list[When]:
    first = _start(master)
    if not _has_rule(master):
        return [first]
    anchor = _native(first, first, zone)
    rules = rruleset()
    rules.rdate(anchor)
    for rule in listed(master.get("RRULE")):
        # dateutil steps through every period of a rule that never matches without yielding,
        # which is only affordable for the frequencies calendar apps offer.
        if str(_first(rule.get("FREQ"))) not in _UNITS:
            raise ValueError("Unsupported repeat frequency")
        rules.rrule(rrulestr(_rule_text(rule, anchor, zone), dtstart=anchor))
    for value in _dates(master.get("RDATE")):
        rules.rdate(_native(value, anchor, zone))
    for value in _dates(master.get("EXDATE")):
        rules.exdate(_native(value, anchor, zone))
    low = _native(start - duration, anchor, zone)
    high = _native(end, anchor, zone)
    values: list[When] = []
    for index, value in enumerate(rules):
        if value >= high or index >= MAX_GENERATED_STARTS:
            break
        if value >= low:
            values.append(value if isinstance(first, datetime) else value.date())
    return values


def _native(value: Any, anchor: datetime | date, zone: tzinfo) -> datetime:
    """Converts a value to the form the series anchor uses, so dateutil can compare them."""
    if isinstance(value, tuple):
        value = value[0]
    if not isinstance(value, datetime):
        value = datetime.combine(value, time())
    if isinstance(anchor, datetime) and anchor.tzinfo is not None:
        return value if value.tzinfo is not None else value.replace(tzinfo=anchor.tzinfo)
    if value.tzinfo is not None:
        return value.astimezone(zone).replace(tzinfo=None)
    return value


def _rule_text(rule, anchor: datetime, zone: tzinfo) -> str:
    rule = rule.copy()
    until = _first(rule.get("UNTIL"))
    if isinstance(until, date):
        value = _native(until, anchor, zone)
        # RFC 5545 makes UNTIL UTC when the series has a zone, and dateutil insists on it.
        rule["UNTIL"] = [value.astimezone(UTC) if value.tzinfo is not None else value]
    return rule.to_ical().decode()


def _dates(property_value: Any) -> list[Any]:
    return [item.dt for entry in listed(property_value) for item in getattr(entry, "dts", [])]


def listed(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _first(values: Any) -> Any:
    if isinstance(values, list):
        return values[0] if values else None
    return values


def _parse_slot(recurrence_id: str) -> When | None:
    try:
        if len(recurrence_id) == 8:
            return date.fromisoformat(recurrence_id)
        return datetime.strptime(recurrence_id + "+0000", "%Y%m%dT%H%M%SZ%z")
    except ValueError:
        return None
