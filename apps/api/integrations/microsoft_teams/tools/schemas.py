# apps/api/integrations/microsoft_teams/tools/schemas.py

"""Typed Microsoft Teams tool result contracts."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from services.agents.runtime.untrusted import UntrustedNode
from services.integrations.context.results import IntegrationFanOutEntry, IntegrationFanOutOutput

from ..references import TeamsMeetingReference

type UntrustedText = str | UntrustedNode
type TranscriptOutcome = Literal["transcript", "no_transcript"]
type AttendanceOutcome = Literal["attendance", "no_attendance"]
type ParticipantRole = Literal["organizer", "presenter", "attendee", "unknown"]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Person(_StrictModel):
    name: UntrustedText
    address: UntrustedText


class Meeting(_StrictModel):
    reference: TeamsMeetingReference
    subject: UntrustedText
    start: str | None
    end: str | None
    time_zone: str
    organizer: Person
    is_organizer: bool
    attendee_count: int = Field(ge=0)
    web_link: UntrustedText


class MeetingsData(_StrictModel):
    meetings: list[Meeting] = Field(max_length=100)
    count: int = Field(ge=0, le=100)
    has_more: bool
    time_zone: str


class _TranscriptData(_StrictModel):
    subject: UntrustedText
    start: str
    end: str
    sessions: list[str] = Field(max_length=5)
    speaker_names: bool
    outcome: TranscriptOutcome
    detail: str | None
    total_bytes: int = Field(ge=0)


class TranscriptData(_TranscriptData):
    markdown: UntrustedText
    offset: int = Field(ge=0)
    end_offset: int = Field(ge=0)
    truncated: bool
    hint: str | None


class TranscriptMatch(_StrictModel):
    offset: int = Field(ge=0)
    excerpt: UntrustedText
    timestamp: str | None
    speaker: UntrustedText | None


class TranscriptFindData(_TranscriptData):
    matches: list[TranscriptMatch] = Field(max_length=25)
    count: int = Field(ge=0, le=25)
    has_more: bool


class Participant(_StrictModel):
    name: UntrustedText
    email: UntrustedText
    role: ParticipantRole
    total_seconds: int = Field(ge=0)
    first_join: str | None
    last_leave: str | None


class AttendanceData(_StrictModel):
    subject: UntrustedText
    start: str
    end: str
    sessions: list[str] = Field(max_length=5)
    outcome: AttendanceOutcome
    detail: str | None
    participants: list[Participant] = Field(max_length=500)
    count: int = Field(ge=0, le=500)
    has_more: bool


class MeetingsEntry(IntegrationFanOutEntry):
    data: MeetingsData | None = None


class TranscriptEntry(IntegrationFanOutEntry):
    data: TranscriptData | None = None


class TranscriptFindEntry(IntegrationFanOutEntry):
    data: TranscriptFindData | None = None


class AttendanceEntry(IntegrationFanOutEntry):
    data: AttendanceData | None = None


class MeetingsOutput(IntegrationFanOutOutput):
    results: list[MeetingsEntry]


class TranscriptOutput(IntegrationFanOutOutput):
    results: list[TranscriptEntry]


class TranscriptFindOutput(IntegrationFanOutOutput):
    results: list[TranscriptFindEntry]


class AttendanceOutput(IntegrationFanOutOutput):
    results: list[AttendanceEntry]
