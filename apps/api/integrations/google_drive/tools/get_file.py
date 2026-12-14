# apps/api/integrations/google_drive/tools/get_file.py

"""Gets one Google Drive file's details and who it's shared with."""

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

from ..operations.get_file import get_file
from ..references import GoogleDriveFileReference
from .schemas import DriveFileDetailsOutput
from .utils import (
    DRIVE_BINDING,
    RESULTS_FIELD,
    bounded_output,
    drive_client,
    google_drive_available,
)


async def google_drive_get_file(
    ctx: RunContext[RuntimeDeps],
    file: Annotated[
        GoogleDriveFileReference,
        Field(description="File reference returned by a Google Drive search or list."),
    ],
) -> dict:
    async def operation(entry, references):
        reference = references[0]

        async def execute():
            return IntegrationAuditOutcome(
                await get_file(
                    drive_client(ctx, entry),
                    account_id=entry.external_id,
                    file_id=reference.file_id,
                ),
                external_ref=reference.file_id,
            )

        return await run_audited_integration_operation(
            ctx, entry, tool_name="google_drive_get_file", operation="get_file", execute=execute
        )

    return bounded_output(
        await run_context_targets(
            ctx, binding=DRIVE_BINDING, references=[file], operation=operation
        )
    )


DEFINITION = RuntimeToolDefinition(
    name="google_drive_get_file",
    function=google_drive_get_file,
    description=(
        "Gets one Google Drive file's details: type, owner, dates, description, link sharing, "
        "and who it's shared with and in which role. Email addresses appear only for people "
        "in the person's own organisation."
    ),
    provider="google_drive",
    label="Get Google Drive File",
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    default_policy=TOOL_POLICY_AUTO,
    takes_ctx=True,
    timeout=60,
    output_model=DriveFileDetailsOutput,
    integration_binding=DRIVE_BINDING,
    availability_check=google_drive_available,
    presentation=ToolPresentation(
        icon="google_drive",
        running_label="Getting Google Drive file details",
        completed_label="Got Google Drive file details",
        failed_label="Couldn't Get Google Drive File Details",
        arg_fields=(
            ToolFieldPresentation(
                key="file", label="File", format="entity", entity_kind="google_drive_file"
            ),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
