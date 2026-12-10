# apps/api/integrations/icloud_calendar/tools/mutations.py

"""Strict input contracts for iCloud Calendar writes."""

from typing import Annotated, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from services.integrations.email_addresses import validate_addresses
from services.integrations.write_inputs import (
    check_event_times,
    local_datetime,
    validate_single_line,
    validate_text,
)

from ..references import ICloudCalendarReference, ICloudEventReference

MAX_ATTENDEES = 100
MAX_EVENT_DAYS = 62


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
    str, Field(strict=True, min_length=1, max_length=255), AfterValidator(validate_single_line)
]
type Start = Annotated[str, Field(strict=True, max_length=32), local_datetime("start")]
type End = Annotated[str, Field(strict=True, max_length=32), local_datetime("end")]
type TimeZone = Annotated[str, Field(strict=True, max_length=64), AfterValidator(_zone)]
type Attendees = Annotated[
    list[Annotated[str, Field(strict=True, max_length=320)]],
    Field(strict=True, max_length=MAX_ATTENDEES),
    AfterValidator(_attendees),
]
type Description = Annotated[
    str, Field(strict=True, max_length=20_000), AfterValidator(validate_text)
]
type Location = Annotated[
    str, Field(strict=True, max_length=255), AfterValidator(validate_single_line)
]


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
        check_event_times(self.start, self.end, max_days=MAX_EVENT_DAYS, is_all_day=self.is_all_day)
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
            check_event_times(self.start, self.end, max_days=MAX_EVENT_DAYS)
        return self


class CancelEventInput(_StrictInput):
    event: ICloudEventReference
