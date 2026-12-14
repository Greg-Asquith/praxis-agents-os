# apps/api/integrations/google_drive/tools/copy_file.py

"""Copies one Google Drive file, optionally with a new title or into another folder."""

from typing import Annotated

from pydantic import Field
from pydantic_ai import ModelRetry, RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_SCOPE_EXTERNAL,
    TOOL_EFFECT_WRITE,
    TOOL_EGRESS_EXTERNAL_WRITE,
    TOOL_POLICY_AUTO,
    RuntimeToolDefinition,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.integrations.write_inputs import model_input, validate_text

from ..operations.copy_file import copy_arguments, copy_file
from ..operations.utils import GOOGLE_FOLDER_TYPE
from ..references import GoogleDriveFileReference
from .schemas import DriveWriteOutput
from .utils import RESULTS_FIELD, google_drive_available
from .writes import DRIVE_WRITE_BINDING, DriveWrite, folder_id, run_drive_write, write_entry


async def google_drive_copy_file(
    ctx: RunContext[RuntimeDeps],
    file: Annotated[
        GoogleDriveFileReference,
        Field(description="File reference from a Google Drive search or list."),
    ],
    title: Annotated[
        str | None,
        Field(max_length=255, description="Title for the copy. Default: Copy of the original's."),
    ] = None,
    folder: Annotated[
        GoogleDriveFileReference | None,
        Field(description="Folder for the copy. Default: the original's folder."),
    ] = None,
) -> dict:
    if file.mime_type == GOOGLE_FOLDER_TYPE:
        raise ModelRetry("Google Drive can't copy a folder. Choose a file.")
    if title is not None:
        title = model_input(lambda: validate_text(" ".join(title.split()))) or None
    parent_id = folder_id(folder)
    entry = write_entry(ctx.deps, file, folder)
    arguments = copy_arguments(file_id=file.file_id, title=title, parent_id=parent_id)

    async def send(client, answer):
        return await copy_file(
            client, account_id=entry.external_id, arguments=arguments, answer=answer
        )

    return await run_drive_write(
        ctx,
        entry=entry,
        write=DriveWrite(
            action="copy",
            fields={"source_id": file.file_id, "parent_id": parent_id},
            send=send,
            title=title,
            parent_id=parent_id,
        ),
    )


DEFINITION = RuntimeToolDefinition(
    name="google_drive_copy_file",
    function=google_drive_copy_file,
    description=(
        "Copies one file in the connected Google Drive. Without a title the copy is named "
        "Copy of the original's title; without a folder it goes in the original's folder, or "
        "My Drive when the person can't add to that folder. Folders can't be copied. Returns "
        "the copy's reference and link. Google may ask the person to confirm first. Not "
        "retried: when Google's reply is lost, the result lists possible matches to check "
        "before trying again."
    ),
    provider="google_drive",
    label="Copy Google Drive File",
    effect=TOOL_EFFECT_WRITE,
    effect_scope=TOOL_EFFECT_SCOPE_EXTERNAL,
    egress=TOOL_EGRESS_EXTERNAL_WRITE,
    default_policy=TOOL_POLICY_AUTO,
    supports_auto=True,
    supports_approval=True,
    takes_ctx=True,
    timeout=60,
    output_model=DriveWriteOutput,
    integration_binding=DRIVE_WRITE_BINDING,
    availability_check=google_drive_available,
    presentation=ToolPresentation(
        icon="google_drive",
        running_label="Copying a Google Drive file",
        completed_label="Copied a Google Drive file",
        failed_label="Couldn't Copy Google Drive File",
        approval_title="Copy Google Drive File",
        approval_prompt="Make a copy of this file in Google Drive. The original doesn't change.",
        approve_label="Approve & Copy",
        arg_fields=(
            ToolFieldPresentation(
                key="file", label="File", format="entity", entity_kind="google_drive_file"
            ),
            ToolFieldPresentation(key="title", label="Title", editable=True, secondary=True),
            ToolFieldPresentation(
                key="folder",
                label="Folder",
                format="entity",
                editable=True,
                secondary=True,
                entity_kind="google_drive_file",
            ),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
