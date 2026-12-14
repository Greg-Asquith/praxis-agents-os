# apps/api/integrations/google_drive/tools/list_folder.py

"""Lists what is directly inside a Google Drive folder, or the top of My Drive."""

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
from services.integrations.context.targeted import run_context_targets
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)

from ..operations.list_folder import MY_DRIVE, list_folder
from ..operations.utils import GOOGLE_FOLDER_TYPE
from ..references import GoogleDriveFileReference
from .schemas import DriveFilesOutput
from .utils import (
    DRIVE_BINDING,
    RESULTS_FIELD,
    bounded_output,
    drive_client,
    google_drive_available,
)


async def google_drive_list_folder(
    ctx: RunContext[RuntimeDeps],
    folder: Annotated[
        GoogleDriveFileReference | None,
        Field(
            description=(
                "Folder reference returned by a Google Drive search or list. "
                "Leave out to list the top of My Drive in each connected account."
            )
        ),
    ] = None,
    limit: Annotated[int, Field(ge=1, le=50)] = 25,
) -> dict:
    if folder is not None and folder.mime_type not in (None, GOOGLE_FOLDER_TYPE):
        raise ModelRetry("That reference is a file, not a folder. Use google_drive_read_file.")

    async def run(entry, folder_id: str):
        async def execute():
            return IntegrationAuditOutcome(
                await list_folder(
                    drive_client(ctx, entry),
                    account_id=entry.external_id,
                    folder_id=folder_id,
                    limit=limit,
                ),
                external_ref=folder_id,
            )

        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="google_drive_list_folder",
            operation="list_folder",
            execute=execute,
        )

    if folder is None:
        result = await run_context_fan_out(
            ctx, binding=DRIVE_BINDING, operation=lambda entry: run(entry, MY_DRIVE)
        )
    else:
        result = await run_context_targets(
            ctx,
            binding=DRIVE_BINDING,
            references=[folder],
            operation=lambda entry, references: run(entry, references[0].file_id),
        )
    return bounded_output(result)


DEFINITION = RuntimeToolDefinition(
    name="google_drive_list_folder",
    function=google_drive_list_folder,
    description=(
        "Browses Google Drive: lists the files and folders directly inside one folder, newest first, "
        "leaving out the bin. Without a folder it lists the top of My Drive. Returns up to 50 "
        "references; pass a folder reference back to open that folder."
    ),
    provider="google_drive",
    label="List Google Drive Folder",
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
        running_label="Listing a Google Drive folder",
        completed_label="Listed a Google Drive folder",
        failed_label="Couldn't List Google Drive Folder",
        arg_fields=(
            ToolFieldPresentation(
                key="folder", label="Folder", format="entity", entity_kind="google_drive_file"
            ),
            ToolFieldPresentation(
                key="limit", label="Maximum Files", format="number", secondary=True
            ),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
