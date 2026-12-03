# apps/api/integrations/microsoft_teams/operations/utils.py

"""Bounds, paths, and provenance for Microsoft Teams provider content."""

from collections.abc import Mapping
from datetime import datetime
from typing import Any, Literal
from urllib.parse import quote, urlsplit

from core.exceptions.integration import IntegrationValidationError
from services.agents.runtime.untrusted import UntrustedNode
from services.integrations.microsoft_graph.time import graph_local_datetime

MEETING_SELECT = (
    "id,subject,start,end,organizer,attendees,isOrganizer,onlineMeeting,isCancelled,type,webLink"
)
NO_TRANSCRIPT_DETAIL = (
    "No transcript was found for this meeting. Only meetings that were transcribed in Teams "
    "have one, and it can take a few minutes to appear after the meeting ends."
)

type SourceKind = Literal["teams_attendance", "teams_meeting", "teams_transcript"]


def text(value: object, limit: int = 500) -> str:
    return value[:limit] if isinstance(value, str) else ""


def untrusted(source_kind: SourceKind, event_id: str, content: str) -> UntrustedNode:
    return UntrustedNode(source_kind=source_kind, source_ref=event_id, content=content)


def teams_error(message: str, code: str, *, operation: str) -> IntegrationValidationError:
    return IntegrationValidationError(
        message, provider_key="microsoft_teams", operation=operation, error_code=code
    )


def object_payload(value: object, *, operation: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise IntegrationValidationError(
            "Microsoft Teams returned an invalid response",
            provider_key="microsoft_teams",
            operation=operation,
        )
    return value


def event_path(event_id: str) -> str:
    return f"/me/events/{quote(event_id, safe='')}"


def meeting_path(meeting_id: str) -> str:
    return f"/me/onlineMeetings/{quote(meeting_id, safe='')}"


def zone_header(time_zone: str) -> dict[str, str]:
    return {"Prefer": f'outlook.timezone="{time_zone}"'}


def teams_join_url(event: Mapping[str, Any]) -> str:
    """Returns the event's Teams join link, or an empty string for any other event."""
    meeting = event.get("onlineMeeting")
    url = text(meeting.get("joinUrl"), 2_000) if isinstance(meeting, dict) else ""
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    # Invitations from other tenants often report an unknown provider, so the link decides.
    return url if parts.scheme == "https" and parts.hostname == "teams.microsoft.com" else ""


def utc_instant(value: object) -> datetime | None:
    # Graph sends UTC with up to seven fractional digits, which `fromisoformat` rejects.
    try:
        return datetime.fromisoformat(value[:19]) if isinstance(value, str) else None
    except ValueError:
        return None


def instant_text(value: datetime) -> str:
    return f"{value:%Y-%m-%dT%H:%M:%S}Z"


def local_time(value: object) -> str | None:
    parsed = graph_local_datetime(value)
    return parsed.isoformat(timespec="seconds") if parsed else None


def meeting_summary(event: Mapping[str, Any], *, time_zone: str) -> dict[str, Any]:
    event_id = text(event.get("id"), 512)
    organizer = event.get("organizer")
    email = organizer.get("emailAddress") if isinstance(organizer, dict) else None
    email = email if isinstance(email, dict) else {}
    attendees = event.get("attendees")
    return {
        "event_id": event_id,
        "subject": untrusted("teams_meeting", event_id, text(event.get("subject"))),
        "start": local_time(event.get("start")),
        "end": local_time(event.get("end")),
        # Graph returns times in the zone named by the Prefer header.
        "time_zone": time_zone,
        "organizer": {
            "name": untrusted("teams_meeting", event_id, text(email.get("name"))),
            "address": untrusted("teams_meeting", event_id, text(email.get("address"), 320)),
        },
        "is_organizer": event.get("isOrganizer") is True,
        "attendee_count": len(attendees) if isinstance(attendees, list) else 0,
        "web_link": untrusted("teams_meeting", event_id, text(event.get("webLink"), 2_000)),
    }
