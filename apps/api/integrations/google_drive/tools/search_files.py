# apps/api/integrations/google_drive/tools/search_files.py

"""Searches each connected Google Drive for files by their words."""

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

from ..operations.search_files import DriveFileType, search_files
from .schemas import DriveFilesOutput
from .utils import (
    DRIVE_BINDING,
    RESULTS_FIELD,
    bounded_output,
    drive_client,
    google_drive_available,
)


async def google_drive_search_files(
    ctx: RunContext[RuntimeDeps],
    query: Annotated[
        str,
        Field(
            min_length=1,
            max_length=200,
            pattern=r"\S",
            description="Words to find in a file's title or text, such as 'Q3 budget'.",
        ),
    ],
    file_type: Annotated[
        DriveFileType, Field(description="Only files of this kind. Default: any.")
    ] = "any",
    limit: Annotated[int, Field(ge=1, le=25)] = 10,
) -> dict:
    async def operation(entry):
        async def execute():
            return IntegrationAuditOutcome(
                await search_files(
                    drive_client(ctx, entry),
                    account_id=entry.external_id,
                    text=query,
                    file_type=file_type,
                    limit=limit,
                )
            )

        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="google_drive_search_files",
            operation="search_files",
            execute=execute,
        )

    return bounded_output(
        await run_context_fan_out(ctx, binding=DRIVE_BINDING, operation=operation)
    )


DEFINITION = RuntimeToolDefinition(
    name="google_drive_search_files",
    function=google_drive_search_files,
    description=(
        "Searches each connected Google Drive for files whose title or text contains the "
        "query words, leaving out the bin. Returns up to 25 file references with type, owner, "
        "and modified date, without file content. Read a file with google_drive_read_file."
    ),
    provider="google_drive",
    label="Search Google Drive",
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
        running_label="Searching Google Drive for {query}",
        completed_label="Searched Google Drive for {query}",
        failed_label="Couldn't Search Google Drive",
        arg_fields=(
            ToolFieldPresentation(key="query", label="Search", format="text"),
            ToolFieldPresentation(
                key="file_type",
                label="File Type",
                format="text",
                secondary=True,
            ),
            ToolFieldPresentation(
                key="limit", label="Maximum Files", format="number", secondary=True
            ),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
