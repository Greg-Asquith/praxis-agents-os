# apps/api/integrations/microsoft_teams/tools/list_meetings.py

"""List Teams meetings in a time window."""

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
from services.integrations.microsoft_graph.time import validate_time_zone
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)

from ..operations.list_meetings import list_meetings
from ..settings import microsoft_teams_settings
from .schemas import MeetingsOutput
from .utils import (
    RESULTS_FIELD,
    TEAMS_ACCOUNT_BINDING,
    bounded_output,
    meeting_result,
    microsoft_teams_available,
    teams_client,
)

LocalDateTime = Annotated[
    str,
    Field(
        min_length=10,
        max_length=32,
        description="Local date and time without a UTC offset, such as 2026-11-16T09:00:00.",
    ),
]


async def microsoft_teams_list_meetings(
    ctx: RunContext[RuntimeDeps],
    start: LocalDateTime,
    end: LocalDateTime,
    time_zone: Annotated[
        str | None,
        Field(max_length=64, description="IANA time zone, such as Europe/London. Defaults to UTC."),
    ] = None,
    limit: Annotated[int, Field(ge=1, le=100)] = 25,
) -> dict:
    max_days = microsoft_teams_settings.MICROSOFT_TEAMS_MAX_RANGE_DAYS
    try:
        start_at, end_at = bounded_window(start, end, max_days=max_days)
        zone = validate_time_zone(time_zone) if time_zone is not None else "UTC"
    except ValueError as exc:
        raise ModelRetry(str(exc)) from None

    async def operation(entry):
        async def execute():
            client = await teams_client(ctx, entry)
            meetings, has_more = await list_meetings(
                client, start=start_at, end=end_at, time_zone=zone, limit=limit
            )
            return IntegrationAuditOutcome(
                {
                    "meetings": [meeting_result(entry, meeting) for meeting in meetings],
                    "count": len(meetings),
                    "has_more": has_more,
                    "time_zone": zone,
                }
            )

        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="microsoft_teams_list_meetings",
            operation="list_meetings",
            execute=execute,
        )

    return bounded_output(
        await run_context_fan_out(ctx, binding=TEAMS_ACCOUNT_BINDING, operation=operation)
    )


DEFINITION = RuntimeToolDefinition(
    name="microsoft_teams_list_meetings",
    function=microsoft_teams_list_meetings,
    description=(
        "Lists the Teams meetings in the user's calendar that overlap a time window, with one "
        "entry per occurrence of a recurring meeting. Cancelled meetings and events without a "
        "Teams link are left out. Times are local to time_zone, which defaults to UTC. Returns "
        "up to 100 meetings; has_more means the window holds more, so narrow it. Pass a "
        "meeting's reference to microsoft_teams_read_transcript. The list doesn't say whether "
        "a meeting was transcribed."
    ),
    provider="microsoft_teams",
    label="List Teams meetings",
    code_eligible=True,
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    default_policy=TOOL_POLICY_AUTO,
    takes_ctx=True,
    timeout=60,
    output_model=MeetingsOutput,
    integration_binding=TEAMS_ACCOUNT_BINDING,
    availability_check=microsoft_teams_available,
    presentation=ToolPresentation(
        icon="microsoft_teams",
        running_label="Listing Teams meetings",
        completed_label="List Teams meetings",
        failed_label="Could not list Teams meetings",
        arg_fields=(
            ToolFieldPresentation(key="start", label="From", format="datetime", editable=True),
            ToolFieldPresentation(key="end", label="To", format="datetime", editable=True),
            ToolFieldPresentation(
                key="time_zone", label="Time Zone", format="text", editable=True, secondary=True
            ),
            ToolFieldPresentation(
                key="limit",
                label="Maximum Results",
                format="number",
                editable=True,
                secondary=True,
            ),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
