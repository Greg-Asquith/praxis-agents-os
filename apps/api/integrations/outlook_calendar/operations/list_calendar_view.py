# apps/api/integrations/outlook_calendar/operations/list_calendar_view.py

"""Lists event occurrences that overlap a zone-local window in one calendar."""

from datetime import datetime

from services.integrations.microsoft_graph import MicrosoftGraphClient
from services.integrations.microsoft_graph.time import (
    calendar_view_bounds,
    overlaps_local_window,
)

from .utils import EVENT_SELECT, calendar_path, event_summary, text, zone_header

# Events in the offset padding before the window can fill a page before in-window events.
_PADDING_ITEMS = 100


async def list_calendar_view(
    client: MicrosoftGraphClient,
    *,
    calendar_id: str,
    start: datetime,
    end: datetime,
    time_zone: str,
    limit: int,
    can_view_private: bool,
) -> list[dict]:
    if not 1 <= limit <= 100:
        raise ValueError("Outlook Calendar listing requires a limit of 1-100")
    events = await client.paginate(
        f"{calendar_path(calendar_id)}/calendarView",
        operation="list_events",
        params={
            **calendar_view_bounds(start, end),
            "$select": EVENT_SELECT,
            "$orderby": "start/dateTime",
            "$top": 100,
        },
        headers=zone_header(time_zone),
        max_items=limit + _PADDING_ITEMS,
        max_pages=5,
    )
    return [
        event_summary(event, time_zone=time_zone, can_view_private=can_view_private)
        for event in events
        if text(event.get("id"), 512) and overlaps_local_window(event, start, end)
    ][:limit]
