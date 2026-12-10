# apps/api/integrations/icloud_calendar/tools/list_events.py

"""List iCloud events in a time window."""

from datetime import datetime, time, timedelta
from typing import Annotated

from pydantic import Field
from pydantic_ai import ModelRetry, RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EGRESS_PROVIDER_QUERY,
    TOOL_POLICY_AUTO,
    RuntimeToolDefinition,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.integrations.context.fan_out import run_context_fan_out
from services.integrations.local_time import bounded_window
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)

from ..operations.events import list_events
from .schemas import EventsOutput
from .utils import (
    ICLOUD_CALENDAR_BINDING,
    RESULTS_FIELD,
    TIME_ZONE_FIELD,
    TimeZone,
    bounded_output,
    calendar_client,
    collection_url,
    event_result,
    hide_private,
    list_zone,
    requested_zone,
)

MAX_RANGE_DAYS = 62
type LocalDateTime = Annotated[
    str | None,
    Field(
        min_length=10,
        max_length=32,
        description="Local date and time without a UTC offset, such as 2026-11-16T09:00:00.",
    ),
]


def _window(start: str | None, end: str | None) -> tuple[datetime, datetime] | None:
    """Returns the naive local window, or None for today in each calendar's zone."""
    if start is None and end is None:
        return None
    if start is None or end is None:
        raise ModelRetry("Pass both start and end, or neither for today.")
    try:
        return bounded_window(start, end, max_days=MAX_RANGE_DAYS)
    except ValueError as exc:
        raise ModelRetry(str(exc)) from None


async def icloud_calendar_list_events(
    ctx: RunContext[RuntimeDeps],
    start: LocalDateTime = None,
    end: LocalDateTime = None,
    time_zone: TimeZone = None,
    query: Annotated[
        str | None, Field(max_length=200, description="Words in the title or location.")
    ] = None,
    limit: Annotated[int, Field(ge=1, le=100)] = 50,
) -> dict:
    window = _window(start, end)
    requested = requested_zone(time_zone)

    async def operation(entry):
        zone = list_zone(entry, requested)

        async def execute():
            if window is None:
                today = datetime.combine(datetime.now(zone).date(), time())
                local_start, local_end = today, today + timedelta(days=1)
            else:
                local_start, local_end = window
            events = await list_events(
                await calendar_client(ctx, entry),
                collection_url=collection_url(entry),
                start=local_start.replace(tzinfo=zone),
                end=local_end.replace(tzinfo=zone),
                zone=zone,
                query=query,
                limit=limit,
                hide_private=hide_private(entry),
            )
            return IntegrationAuditOutcome(
                {
                    "events": [event_result(entry, event) for event in events],
                    "count": len(events),
                    "time_zone": zone.key,
                }
            )

        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="icloud_calendar_list_events",
            operation="list_events",
            execute=execute,
        )

    return bounded_output(
        await run_context_fan_out(ctx, binding=ICLOUD_CALENDAR_BINDING, operation=operation)
    )


DEFINITION = RuntimeToolDefinition(
    name="icloud_calendar_list_events",
    function=icloud_calendar_list_events,
    description=(
        "Lists events that overlap a time window (today by default, at most 62 days) in each "
        "selected iCloud calendar, with each occurrence of a repeating event listed once. "
        "Times are in time_zone, which defaults to the zone of the current time. All-day events "
        "give dates only. A calendar that fails returns an error entry, never an empty list."
    ),
    provider="icloud_calendar",
    label="List iCloud Events",
    code_eligible=True,
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    default_policy=TOOL_POLICY_AUTO,
    takes_ctx=True,
    timeout=60,
    output_model=EventsOutput,
    integration_binding=ICLOUD_CALENDAR_BINDING,
    presentation=ToolPresentation(
        icon="icloud_calendar",
        running_label="Listing iCloud events",
        completed_label="Listed iCloud events",
        failed_label="Couldn't List iCloud Events",
        arg_fields=(
            ToolFieldPresentation(
                key="start", label="From", format="datetime", editable=True, secondary=True
            ),
            ToolFieldPresentation(
                key="end", label="To", format="datetime", editable=True, secondary=True
            ),
            ToolFieldPresentation(key="query", label="Search", editable=True, secondary=True),
            TIME_ZONE_FIELD,
            ToolFieldPresentation(
                key="limit",
                label="Maximum Events",
                format="number",
                editable=True,
                secondary=True,
            ),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
