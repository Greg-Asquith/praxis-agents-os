# apps/api/integrations/icloud_calendar/tools/schemas.py

"""Typed iCloud Calendar tool-result contracts."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from services.agents.runtime.untrusted import UntrustedNode
from services.integrations.context.results import IntegrationFanOutEntry, IntegrationFanOutOutput

from ..references import ICloudEventReference

type UntrustedText = str | UntrustedNode


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Person(_StrictModel):
    name: UntrustedText
    address: UntrustedText


class Event(_StrictModel):
    reference: ICloudEventReference
    subject: UntrustedText
    start: str = Field(description="ISO 8601 with offset in time_zone, or a date if all day.")
    end: str = Field(description="Exclusive; for an all-day event, the day after it ends.")
    event_time_zone: str | None = Field(description="The event's own zone; null if all day.")
    is_all_day: bool
    is_floating: bool = Field(description="The event has no zone, so it is read in time_zone.")
    location: UntrustedText
    organizer: Person | None
    attendee_count: int = Field(ge=0)
    is_recurring: bool
    status: Literal["confirmed", "tentative", "cancelled"]
    sensitivity: Literal["public", "private", "confidential"]


class Attendee(Person):
    status: Literal["accepted", "declined", "tentative", "delegated", "needs_action"]
    # What iCloud reports it did with this attendee's invitation.
    invitation: Literal["sent", "delivered", "failed", "not_sent"]
    # iCloud's own delivery code (RFC 6638), such as 5.1, for diagnosing a failure.
    invitation_code: str | None


class EventDetail(Event):
    body: UntrustedText
    truncated: bool
    attendees: list[Attendee] = Field(max_length=100)
    recurrence_summary: str | None
    url: UntrustedText | None


class EventsData(_StrictModel):
    events: list[Event] = Field(max_length=100)
    count: int = Field(ge=0, le=100)
    time_zone: str


class EventData(EventDetail):
    time_zone: str


class EventsEntry(IntegrationFanOutEntry):
    data: EventsData | None = None


class EventEntry(IntegrationFanOutEntry):
    data: EventData | None = None


class EventsOutput(IntegrationFanOutOutput):
    results: list[EventsEntry]


class EventOutput(IntegrationFanOutOutput):
    results: list[EventEntry]


class WriteData(_StrictModel):
    event: ICloudEventReference | None
    action: Literal["create", "update", "cancelled", "deleted"]
    outcome: Literal["applied", "failed", "unverified"]
    error_code: str | None
    detail: str | None


class WriteEntry(IntegrationFanOutEntry):
    data: WriteData | None = None


class WriteOutput(IntegrationFanOutOutput):
    results: list[WriteEntry]
