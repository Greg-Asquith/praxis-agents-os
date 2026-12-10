# apps/api/services/integrations/local_time.py

"""Zone-less local date and time arguments shared by calendar tools."""

from datetime import datetime, timedelta


def parse_local_datetime(value: str, *, field: str) -> datetime:
    """Returns the naive date and time in ISO 8601 text that has no UTC offset.

    Raises:
        ValueError: If the text is not ISO 8601 or includes an offset.
    """
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        raise ValueError(
            f"{field} must be an ISO 8601 date and time, such as 2026-11-16T09:00:00."
        ) from None
    if parsed.tzinfo is not None:
        raise ValueError(f"{field} must not include a UTC offset. Pass the zone as time_zone.")
    return parsed.replace(microsecond=0)


def bounded_window(start: str, end: str, *, max_days: int) -> tuple[datetime, datetime]:
    """Returns the parsed window after checking its order and length.

    Raises:
        ValueError: If the window is reversed, empty, or longer than its bound.
    """
    start_at = parse_local_datetime(start, field="start")
    end_at = parse_local_datetime(end, field="end")
    if end_at <= start_at:
        raise ValueError("end must be after start.")
    if end_at - start_at > timedelta(days=max_days):
        raise ValueError(f"The time window can be at most {max_days} days.")
    return start_at, end_at
