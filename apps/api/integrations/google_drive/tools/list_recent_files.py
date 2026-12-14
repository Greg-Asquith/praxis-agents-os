# apps/api/integrations/google_drive/tools/list_recent_files.py

"""Lists the files the person worked on most recently in each connected Google Drive."""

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
from services.integrations.context.fan_out import run_context_fan_out
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)

from ..operations.list_recent_files import list_recent_files
from .schemas import DriveFilesOutput
from .utils import (
    DRIVE_BINDING,
    RESULTS_FIELD,
    bounded_output,
    drive_client,
    google_drive_available,
)


async def google_drive_list_recent_files(
    ctx: RunContext[RuntimeDeps],
    limit: Annotated[int, Field(ge=1, le=25)] = 10,
) -> dict:
    async def operation(entry):
        async def execute():
            return IntegrationAuditOutcome(
                await list_recent_files(
                    drive_client(ctx, entry), account_id=entry.external_id, limit=limit
                )
            )

        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="google_drive_list_recent_files",
            operation="list_recent_files",
            execute=execute,
        )

    return bounded_output(
        await run_context_fan_out(ctx, binding=DRIVE_BINDING, operation=operation)
    )


DEFINITION = RuntimeToolDefinition(
    name="google_drive_list_recent_files",
    function=google_drive_list_recent_files,
    description=(
        "Lists the files the person opened or changed most recently in each connected Google "
        "Drive, newest first. Returns up to 25 file references with type, owner, and modified "
        "date, without file content."
    ),
    provider="google_drive",
    label="List Recent Google Drive Files",
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    default_policy=TOOL_POLICY_AUTO,
    takes_ctx=True,
    timeout=60,
    output_model=DriveFilesOutput,
    integration_binding=DRIVE_BINDING,
    availability_check=google_drive_available,
    presentation=ToolPresentation(
        icon="google_drive",
        running_label="Listing recent Google Drive files",
        completed_label="Listed recent Google Drive files",
        failed_label="Couldn't List Recent Google Drive Files",
        arg_fields=(
            ToolFieldPresentation(
                key="limit", label="Maximum Files", format="number", secondary=True
            ),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
