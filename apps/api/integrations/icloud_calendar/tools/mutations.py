# apps/api/integrations/icloud_calendar/tools/mutations.py

"""Strict input contracts for iCloud Calendar writes."""

from typing import Annotated, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from services.integrations.email_addresses import validate_addresses
from services.integrations.local_time import parse_local_datetime

from ..references import ICloudCalendarReference, ICloudEventReference

MAX_ATTENDEES = 100
MAX_EVENT_DAYS = 62


def _text(value: str) -> str:
    if any(ord(char) < 32 and char not in "\n\r\t" for char in value):
        raise ValueError("Text cannot contain control characters.")
    return value


def _single_line(value: str) -> str:
    if any(ord(char) < 32 for char in value):
        raise ValueError("Enter a single line of text.")
    return value


def _local(field: str):
    def validate(value: str) -> str:
        return parse_local_datetime(value, field=field).isoformat(timespec="seconds")

    return AfterValidator(validate)


def _zone(value: str) -> str:
    try:
        return ZoneInfo(value.strip()).key
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(
            f"{value} is not a known time zone. Use an IANA zone, such as Europe/London."
        ) from None


def _attendees(value: list[str]) -> list[str]:
    return validate_addresses(value, limit=MAX_ATTENDEES, field="attendees") if value else []


type Subject = Annotated[
    str, Field(strict=True, min_length=1, max_length=255), AfterValidator(_single_line)
]
type Start = Annotated[str, Field(strict=True, max_length=32), _local("start")]
type End = Annotated[str, Field(strict=True, max_length=32), _local("end")]
type TimeZone = Annotated[str, Field(strict=True, max_length=64), AfterValidator(_zone)]
type Attendees = Annotated[
    list[Annotated[str, Field(strict=True, max_length=320)]],
    Field(strict=True, max_length=MAX_ATTENDEES),
    AfterValidator(_attendees),
]
type Description = Annotated[str, Field(strict=True, max_length=20_000), AfterValidator(_text)]
type Location = Annotated[str, Field(strict=True, max_length=255), AfterValidator(_single_line)]


def _check_times(start: str, end: str, *, is_all_day: bool = False) -> None:
    start_at = parse_local_datetime(start, field="start")
    end_at = parse_local_datetime(end, field="end")
    if end_at <= start_at:
        raise ValueError("end must be after start.")
    if (end_at - start_at).days > MAX_EVENT_DAYS:
        raise ValueError(f"An event can last at most {MAX_EVENT_DAYS} days.")
    if is_all_day and (
        start_at.time() != end_at.time() or start_at.time().isoformat() != "00:00:00"
    ):
        raise ValueError(
            "An all-day event starts and ends at midnight, such as 2026-11-16T00:00:00."
        )


class _StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CreateEventInput(_StrictInput):
    subject: Subject
    start: Start
    end: End
    time_zone: TimeZone | None = None
    attendees: Attendees | None = None
    description: Description = ""
    location: Location = ""
    is_all_day: bool = False
    calendar: ICloudCalendarReference | None = None

    @model_validator(mode="after")
    def validate_times(self) -> Self:
        _check_times(self.start, self.end, is_all_day=self.is_all_day)
        return self


class UpdateEventInput(_StrictInput):
    event: ICloudEventReference
    subject: Subject | None = None
    start: Start | None = None
    end: End | None = None
    time_zone: TimeZone | None = None
    attendees: Attendees | None = None
    description: Description | None = None
    location: Location | None = None

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        changes = (self.subject, self.start, self.attendees, self.description, self.location)
        if all(value is None for value in changes):
            raise ValueError("Set at least one field to update the event.")
        if (self.start is None) != (self.end is None):
            raise ValueError("Set start and end together to move the event.")
        if self.start is None and self.time_zone is not None:
            raise ValueError("Set start and end with time_zone to move the event.")
        if self.start is not None and self.end is not None:
            _check_times(self.start, self.end)
        return self


class CancelEventInput(_StrictInput):
    event: ICloudEventReference
