# apps/api/integrations/microsoft_teams/tools/get_attendance.py

"""Get who attended one Teams meeting occurrence."""

from typing import Annotated

from pydantic import Field
from pydantic_ai import RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EGRESS_PROVIDER_QUERY,
    TOOL_POLICY_AUTO,
    RuntimeToolDefinition,
    ToolPresentation,
)
from services.integrations.context.targeted import run_context_targets
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)

from ..operations.attendance import read_attendance
from ..references import TeamsMeetingReference
from .schemas import AttendanceOutput
from .utils import (
    MEETING_FIELD,
    RESULTS_FIELD,
    TEAMS_ACCOUNT_BINDING,
    bounded_output,
    microsoft_teams_available,
    teams_client,
)


async def microsoft_teams_get_attendance(
    ctx: RunContext[RuntimeDeps],
    meeting: Annotated[
        TeamsMeetingReference,
        Field(description="Meeting reference returned by microsoft_teams_list_meetings."),
    ],
) -> dict:
    async def operation(entry, references):
        reference = references[0]

        async def execute():
            client = await teams_client(ctx, entry)
            return IntegrationAuditOutcome(
                await read_attendance(client, event_id=reference.event_id),
                external_ref=reference.event_id,
            )

        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="microsoft_teams_get_attendance",
            operation="get_attendance",
            execute=execute,
        )

    return bounded_output(
        await run_context_targets(
            ctx, binding=TEAMS_ACCOUNT_BINDING, references=[meeting], operation=operation
        )
    )


DEFINITION = RuntimeToolDefinition(
    name="microsoft_teams_get_attendance",
    function=microsoft_teams_get_attendance,
    description=(
        "Says who attended one occurrence of a Teams meeting and for how long, using its "
        "meeting reference. Returns up to 500 participants, longest attendance first, each "
        "with a name, email address, role, total_seconds, and first join and last leave times "
        "in UTC. outcome is no_attendance when Teams has no attendance report for the "
        "occurrence. Teams usually lets only the organiser or a co-organiser read attendance."
    ),
    provider="microsoft_teams",
    label="Get Teams attendance",
    code_eligible=True,
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    default_policy=TOOL_POLICY_AUTO,
    takes_ctx=True,
    timeout=60,
    output_model=AttendanceOutput,
    integration_binding=TEAMS_ACCOUNT_BINDING,
    availability_check=microsoft_teams_available,
    presentation=ToolPresentation(
        icon="microsoft_teams",
        running_label="Getting Teams attendance",
        completed_label="Get Teams attendance",
        failed_label="Could not get Teams attendance",
        arg_fields=(MEETING_FIELD,),
        result_fields=RESULTS_FIELD,
    ),
)
