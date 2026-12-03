# apps/api/integrations/microsoft_teams/tools/find_in_transcript.py

"""Find literal text in the transcript of one Teams meeting occurrence."""

from typing import Annotated

from pydantic import Field
from pydantic_ai import RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EGRESS_PROVIDER_QUERY,
    TOOL_POLICY_AUTO,
    RuntimeToolDefinition,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.integrations.context.targeted import run_context_targets
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)

from ..operations.find_in_transcript import find_in_transcript
from ..references import TeamsMeetingReference
from .schemas import TranscriptFindOutput
from .utils import (
    MEETING_FIELD,
    RESULTS_FIELD,
    TEAMS_ACCOUNT_BINDING,
    bounded_output,
    microsoft_teams_available,
    teams_client,
)


async def microsoft_teams_find_in_transcript(
    ctx: RunContext[RuntimeDeps],
    meeting: Annotated[
        TeamsMeetingReference,
        Field(description="Meeting reference returned by microsoft_teams_list_meetings."),
    ],
    query: Annotated[str, Field(min_length=1, max_length=200)],
    limit: Annotated[int, Field(ge=1, le=25)] = 10,
) -> dict:
    async def operation(entry, references):
        reference = references[0]

        async def execute():
            client = await teams_client(ctx, entry)
            return IntegrationAuditOutcome(
                await find_in_transcript(
                    client, event_id=reference.event_id, query=query, limit=limit
                ),
                external_ref=reference.event_id,
            )

        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="microsoft_teams_find_in_transcript",
            operation="find_in_transcript",
            execute=execute,
        )

    return bounded_output(
        await run_context_targets(
            ctx, binding=TEAMS_ACCOUNT_BINDING, references=[meeting], operation=operation
        )
    )


DEFINITION = RuntimeToolDefinition(
    name="microsoft_teams_find_in_transcript",
    function=microsoft_teams_find_in_transcript,
    description=(
        "Finds case-insensitive literal text in the whole transcript of one Teams meeting "
        "occurrence, including speaker names. Returns up to 25 speaker turns that contain it, "
        "each with an excerpt, its timestamp, and its speaker. Pass a match's byte offset to "
        "microsoft_teams_read_transcript to read the discussion from that turn. The text must "
        "fall within one speaker turn."
    ),
    provider="microsoft_teams",
    label="Find in Teams transcript",
    code_eligible=True,
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    default_policy=TOOL_POLICY_AUTO,
    takes_ctx=True,
    timeout=60,
    output_model=TranscriptFindOutput,
    integration_binding=TEAMS_ACCOUNT_BINDING,
    availability_check=microsoft_teams_available,
    presentation=ToolPresentation(
        icon="microsoft_teams",
        running_label="Finding text in Teams transcript",
        completed_label="Found text in Teams transcript",
        failed_label="Could not find text in Teams transcript",
        arg_fields=(
            MEETING_FIELD,
            ToolFieldPresentation(key="query", label="Query", format="text"),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
