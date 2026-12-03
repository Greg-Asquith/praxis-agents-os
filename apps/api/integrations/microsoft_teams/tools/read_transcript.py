# apps/api/integrations/microsoft_teams/tools/read_transcript.py

"""Read the transcript of one Teams meeting occurrence."""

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

from ..operations.read_transcript_window import read_transcript_window
from ..references import TeamsMeetingReference
from .schemas import TranscriptOutput
from .utils import (
    MEETING_FIELD,
    RESULTS_FIELD,
    TEAMS_ACCOUNT_BINDING,
    bounded_output,
    microsoft_teams_available,
    teams_client,
)


async def microsoft_teams_read_transcript(
    ctx: RunContext[RuntimeDeps],
    meeting: Annotated[
        TeamsMeetingReference,
        Field(description="Meeting reference returned by microsoft_teams_list_meetings."),
    ],
    offset: Annotated[int, Field(ge=0)] = 0,
    max_bytes: Annotated[int, Field(ge=4, le=65536)] = 65536,
) -> dict:
    async def operation(entry, references):
        reference = references[0]

        async def execute():
            client = await teams_client(ctx, entry)
            return IntegrationAuditOutcome(
                await read_transcript_window(
                    client, event_id=reference.event_id, offset=offset, max_bytes=max_bytes
                ),
                external_ref=reference.event_id,
            )

        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="microsoft_teams_read_transcript",
            operation="read_transcript",
            execute=execute,
        )

    return bounded_output(
        await run_context_targets(
            ctx, binding=TEAMS_ACCOUNT_BINDING, references=[meeting], operation=operation
        )
    )


DEFINITION = RuntimeToolDefinition(
    name="microsoft_teams_read_transcript",
    function=microsoft_teams_read_transcript,
    description=(
        "Reads what was said in one occurrence of a Teams meeting, using its meeting reference. "
        "Returns one UTF-8 byte window of up to 64 KiB of lines in the form "
        "[HH:MM:SS] Speaker: text, with a heading for each transcribed session. Continue from "
        "end_offset while truncated is true, or use microsoft_teams_find_in_transcript to reach "
        "a topic with fewer reads. outcome is no_transcript when the meeting was not "
        "transcribed. speaker_names is false when the organisation withholds speaker names."
    ),
    provider="microsoft_teams",
    label="Read Teams transcript",
    code_eligible=True,
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    default_policy=TOOL_POLICY_AUTO,
    takes_ctx=True,
    timeout=60,
    output_model=TranscriptOutput,
    integration_binding=TEAMS_ACCOUNT_BINDING,
    availability_check=microsoft_teams_available,
    presentation=ToolPresentation(
        icon="microsoft_teams",
        running_label="Reading Teams transcript",
        completed_label="Read Teams transcript",
        failed_label="Could not read Teams transcript",
        arg_fields=(MEETING_FIELD,),
        result_fields=RESULTS_FIELD,
    ),
)
