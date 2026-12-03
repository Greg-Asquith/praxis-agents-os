# apps/api/integrations/microsoft_teams/operations/list_meetings.py

"""Lists Teams meetings that overlap a zone-local window in the user's calendar."""

from datetime import datetime

from services.integrations.microsoft_graph import MicrosoftGraphClient
from services.integrations.microsoft_graph.time import (
    calendar_view_bounds,
    overlaps_local_window,
)

from .utils import MEETING_SELECT, meeting_summary, teams_join_url, text, zone_header

# Other calendar events share the pages, so the scan reads more than it returns.
_MAX_EVENTS = 500


async def list_meetings(
    client: MicrosoftGraphClient,
    *,
    start: datetime,
    end: datetime,
    time_zone: str,
    limit: int,
) -> tuple[list[dict], bool]:
    """Returns up to `limit` meetings and whether the window holds more."""
    if not 1 <= limit <= 100:
        raise ValueError("Microsoft Teams meeting listing requires a limit of 1-100")
    events = await client.paginate(
        "/me/calendarView",
        operation="list_meetings",
        params={
            **calendar_view_bounds(start, end),
            "$select": MEETING_SELECT,
            "$orderby": "start/dateTime",
            "$top": 100,
        },
        headers=zone_header(time_zone),
        max_items=_MAX_EVENTS,
        max_pages=5,
    )
    meetings = [
        meeting_summary(event, time_zone=time_zone)
        for event in events
        if text(event.get("id"), 512)
        and overlaps_local_window(event, start, end)
        and teams_join_url(event)
        and event.get("isCancelled") is not True
    ]
    return meetings[:limit], len(meetings) > limit or len(events) >= _MAX_EVENTS
