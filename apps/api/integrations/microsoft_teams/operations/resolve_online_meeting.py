# apps/api/integrations/microsoft_teams/operations/resolve_online_meeting.py

"""Resolves one calendar occurrence to its Teams online meeting."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from core.exceptions.integration import IntegrationNotFoundError, IntegrationPermissionError
from services.integrations.http import IntegrationRequestPolicy
from services.integrations.microsoft_graph import MicrosoftGraphClient
from services.integrations.microsoft_graph.time import graph_local_datetime

from .utils import event_path, object_payload, teams_error, teams_join_url, text, zone_header

_OPERATION = "resolve_online_meeting"
# A recurring meeting keeps one meeting ID, so start times pick the occurrence's sessions.
EARLY_START = timedelta(minutes=60)
LATE_START = timedelta(minutes=180)
MAX_SESSIONS = 5


@dataclass(frozen=True)
class OnlineMeeting:
    """A meeting occurrence; `start` and `end` are UTC without an offset."""

    meeting_id: str
    subject: str
    start: datetime
    end: datetime

    def held(self, started_at: datetime) -> bool:
        """Checks whether a session that started at this UTC time belongs to the occurrence."""
        return self.start - EARLY_START <= started_at <= self.end + LATE_START


async def resolve_online_meeting(client: MicrosoftGraphClient, *, event_id: str) -> OnlineMeeting:
    """Returns the online meeting behind a calendar event.

    The join link comes from the event Graph returns, never from the caller.

    Raises:
        IntegrationValidationError: If the event is gone, is a whole series, is not a Teams
            meeting, or Teams has no meeting record for this account.
    """
    try:
        event = object_payload(
            await client.get(
                event_path(event_id),
                operation=_OPERATION,
                policy=IntegrationRequestPolicy.READ,
                params={"$select": "subject,start,end,onlineMeeting,type"},
                # UTC times compare directly with transcript and report timestamps.
                headers=zone_header("UTC"),
            ),
            operation=_OPERATION,
        )
    except IntegrationNotFoundError:
        raise teams_error(
            "This meeting is no longer in the calendar. List the meetings again.",
            "meeting_unavailable",
            operation=_OPERATION,
        ) from None
    if event.get("type") == "seriesMaster":
        raise teams_error(
            "This is a whole recurring series. Use microsoft_teams_list_meetings to choose one "
            "occurrence.",
            "series_not_supported",
            operation=_OPERATION,
        )
    join_url = teams_join_url(event)
    start = graph_local_datetime(event.get("start"))
    end = graph_local_datetime(event.get("end"))
    if not join_url or start is None or end is None:
        raise teams_error(
            "This calendar event is not a Teams meeting.", "not_teams_meeting", operation=_OPERATION
        )
    return OnlineMeeting(
        meeting_id=await _meeting_id(client, join_url),
        subject=text(event.get("subject")),
        start=start,
        end=end,
    )


async def _meeting_id(client: MicrosoftGraphClient, join_url: str) -> str:
    unavailable = teams_error(
        "Teams has no record of this meeting for this account. It may have expired, or Teams "
        "may let only its organiser read it.",
        "meeting_unavailable",
        operation=_OPERATION,
    )
    escaped = join_url.replace("'", "''")
    try:
        payload = await client.get(
            "/me/onlineMeetings",
            operation=_OPERATION,
            policy=IntegrationRequestPolicy.READ,
            params={"$filter": f"JoinWebUrl eq '{escaped}'"},
        )
    except IntegrationNotFoundError:
        raise unavailable from None
    except IntegrationPermissionError as exc:
        # A tenant setting has its own message; any other refusal is about this meeting.
        if exc.error_code:
            raise
        raise unavailable from None
    values = payload.get("value") if isinstance(payload, dict) else None
    for item in values if isinstance(values, list) else []:
        meeting_id = item.get("id") if isinstance(item, dict) else None
        if isinstance(meeting_id, str) and 1 <= len(meeting_id) <= 1_000:
            return meeting_id
    raise unavailable
