# apps/api/services/integrations/microsoft_graph/time.py

"""Zone-explicit date and time values for Microsoft Graph calendar requests."""

import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_TIME_ZONE_LENGTH = 64
# Every UTC offset in use falls between -12:00 and +14:00.
UTC_OFFSET_PADDING = (timedelta(hours=14), timedelta(hours=12))
_WINDOWS_ZONE = re.compile(
    r"(?:[A-Za-z][A-Za-z .\-]{0,48} Standard Time|Russia Time Zone \d{1,2}|UTC(?:[+-]\d{2})?)"
)


def validate_time_zone(value: str) -> str:
    """Returns the zone when it is an IANA name or a Windows zone name.

    Raises:
        ValueError: If the zone is neither.
    """
    zone = value.strip()
    if not 0 < len(zone) <= MAX_TIME_ZONE_LENGTH:
        raise ValueError("time_zone must be an IANA time zone, such as Europe/London.")
    if _WINDOWS_ZONE.fullmatch(zone):
        return zone
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(
            f"{zone} is not a known time zone. Use an IANA time zone, such as Europe/London."
        ) from None
    return zone


def calendar_view_bounds(start: datetime, end: datetime) -> dict[str, str]:
    """Returns `calendarView` bounds that cover a zone-local window in any time zone.

    `calendarView` reads offset-less bounds as UTC, and Windows zone names have no local
    offset table, so the bounds are padded by the widest offsets. Filter the events with
    `overlaps_local_window` on the zone-local times Graph returns.
    """
    before, after = UTC_OFFSET_PADDING
    return {
        "startDateTime": f"{(start - before).isoformat(timespec='seconds')}Z",
        "endDateTime": f"{(end + after).isoformat(timespec='seconds')}Z",
    }


def overlaps_local_window(event: dict, start: datetime, end: datetime) -> bool:
    """Checks whether an event's zone-local times overlap the window."""
    event_start = graph_local_datetime(event.get("start"))
    event_end = graph_local_datetime(event.get("end"))
    if event_start is None or event_end is None:
        return False
    return event_start < end and (event_end > start or event_start == start)


def graph_date_time(value: datetime, time_zone: str) -> dict[str, str]:
    """Returns a Graph `dateTimeTimeZone` value."""
    return {"dateTime": value.isoformat(timespec="seconds"), "timeZone": time_zone}


def graph_local_datetime(value: object) -> datetime | None:
    """Returns the naive local time in a Graph `dateTimeTimeZone` value."""
    raw = value.get("dateTime") if isinstance(value, dict) else None
    if not isinstance(raw, str):
        return None
    # Graph sends seven fractional digits, which `fromisoformat` rejects.
    try:
        parsed = datetime.fromisoformat(raw[:19])
    except ValueError:
        return None
    return parsed if parsed.tzinfo is None else None
