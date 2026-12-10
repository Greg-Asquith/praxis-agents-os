# apps/api/integrations/outlook_calendar/tools/mutations.py

"""Strict input contracts for Outlook Calendar writes."""

from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from services.integrations.email_addresses import validate_addresses
from services.integrations.microsoft_graph.time import validate_time_zone
from services.integrations.write_inputs import (
    check_event_times,
    local_datetime,
    validate_single_line,
    validate_text,
)

from ..references import OutlookCalendarReference, OutlookEventReference
from ..settings import outlook_calendar_settings

MAX_ATTENDEES = 100


def _attendees(value: list[str]) -> list[str]:
    return validate_addresses(value, limit=MAX_ATTENDEES, field="attendees") if value else []


type Subject = Annotated[
    str, Field(strict=True, min_length=1, max_length=255), AfterValidator(validate_single_line)
]
type Start = Annotated[str, Field(strict=True, max_length=32), local_datetime("start")]
type End = Annotated[str, Field(strict=True, max_length=32), local_datetime("end")]
type TimeZone = Annotated[
    str, Field(strict=True, max_length=64), AfterValidator(validate_time_zone)
]
type Attendees = Annotated[
    list[Annotated[str, Field(strict=True, max_length=320)]],
    Field(strict=True, max_length=MAX_ATTENDEES),
    AfterValidator(_attendees),
]
type EventBody = Annotated[
    str, Field(strict=True, max_length=50_000), AfterValidator(validate_text)
]
type Location = Annotated[
    str, Field(strict=True, max_length=255), AfterValidator(validate_single_line)
]
type Comment = Annotated[str, Field(strict=True, max_length=2_000), AfterValidator(validate_text)]


class _StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CreateEventInput(_StrictInput):
    subject: Subject
    start: Start
    end: End
    time_zone: TimeZone | None = None
    attendees: Attendees | None = None
    body_html: EventBody = ""
    location: Location = ""
    is_online_meeting: bool = False
    is_all_day: bool = False
    show_as: Literal["free", "tentative", "busy", "oof", "workingElsewhere"] = "busy"
    calendar: OutlookCalendarReference | None = None

    @model_validator(mode="after")
    def validate_times(self) -> Self:
        check_event_times(
            self.start,
            self.end,
            max_days=outlook_calendar_settings.OUTLOOK_CALENDAR_MAX_RANGE_DAYS,
            is_all_day=self.is_all_day,
        )
        return self


class UpdateEventInput(_StrictInput):
    event: OutlookEventReference
    subject: Subject | None = None
    start: Start | None = None
    end: End | None = None
    time_zone: TimeZone | None = None
    attendees: Attendees | None = None
    body_html: EventBody | None = None
    location: Location | None = None

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        changes = (self.subject, self.start, self.attendees, self.body_html, self.location)
        if all(value is None for value in changes):
            raise ValueError("Set at least one field to update the event.")
        if (self.start is None) != (self.end is None):
            raise ValueError("Set start and end together to move the event.")
        if self.start is None and self.time_zone is not None:
            raise ValueError("Set start and end with time_zone to move the event.")
        if self.start is not None and self.end is not None:
            check_event_times(
                self.start,
                self.end,
                max_days=outlook_calendar_settings.OUTLOOK_CALENDAR_MAX_RANGE_DAYS,
            )
        return self


class RespondToEventInput(_StrictInput):
    event: OutlookEventReference
    response: Literal["accept", "tentative", "decline"]
    comment: Comment = ""
    send_response: bool = True


class CancelEventInput(_StrictInput):
    event: OutlookEventReference
    comment: Comment = ""
