# apps/api/integrations/google_drive/tools/read_file.py

"""Reads one Google Drive file as text, and shows the agent an image file itself."""

from typing import Annotated

from pydantic import Field
from pydantic_ai import ModelRetry, RunContext, ToolReturn
from pydantic_ai.messages import BinaryContent

from core.exceptions.general import AppValidationError
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EGRESS_PROVIDER_QUERY,
    TOOL_POLICY_AUTO,
    RuntimeToolDefinition,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.agents.runtime.tools.files.utils import agent_model_supports_vision
from services.integrations.account_reads.domain import AccountReadDeps
from services.integrations.context.targeted import run_context_targets
from services.integrations.files import save_tool_result
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)

from ..operations.download_image import IMAGE_TYPES, download_image
from ..operations.read_file import read_file
from ..references import GoogleDriveFileReference
from .schemas import DriveFileTextOutput
from .utils import (
    DRIVE_BINDING,
    MAX_RESULT_BYTES,
    RESULTS_FIELD,
    bounded_output,
    drive_client,
    google_drive_available,
)

# Drive's text of a Sheet can leave out rows; the Sheets tools read every cell.
SPREADSHEET_TYPE = "application/vnd.google-apps.spreadsheet"
# The types Google's read_file_content lists; anything else fails before a request.
_READABLE_TYPES = frozenset(
    {
        "application/vnd.google-apps.document",
        "application/vnd.google-apps.presentation",
        "application/vnd.google-apps.spreadsheet",
        "application/pdf",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/vnd.oasis.opendocument.spreadsheet",
        "application/vnd.oasis.opendocument.presentation",
        "application/vnd.oasis.opendocument.text",
        "image/png",
        "image/jpeg",
        "image/jpg",
    }
)


def readable(mime_type: str | None) -> bool:
    """Checks whether Google can return a file of this type as text; unknown types may try."""
    if mime_type is None:
        return True
    return mime_type in _READABLE_TYPES or mime_type.startswith(("text/", "video/"))


async def google_drive_read_file(
    ctx: RunContext[RuntimeDeps],
    file: Annotated[
        GoogleDriveFileReference,
        Field(description="File reference returned by a Google Drive search or list."),
    ],
    include_comments: Annotated[
        bool, Field(description="Include the file's comment threads. Default: false.")
    ] = False,
) -> dict | ToolReturn:
    if not readable(file.mime_type):
        raise ModelRetry(
            "Google Drive can't return this type of file as text. Choose a document, "
            "spreadsheet, presentation, PDF, image, or text file, or save this one with "
            "google_drive_save_to_files."
        )

    if file.mime_type == SPREADSHEET_TYPE:
        raise ModelRetry(
            "This is a Google Sheet. Read it with google_drive_get_spreadsheet, then "
            f"google_drive_read_spreadsheet_range, passing {file.file_id} as the spreadsheet."
        )

    # Google's text for an image is its own reading of it; the agent gets the picture too.
    # A read with no run has no model to show a picture to, and no conversation to keep it on.
    wants_image = (
        file.mime_type in IMAGE_TYPES
        and not isinstance(ctx.deps, AccountReadDeps)
        and agent_model_supports_vision(ctx.deps)
    )
    image: tuple[bytes, str] | None = None

    async def operation(entry, references):
        reference = references[0]

        async def execute():
            nonlocal image
            client = drive_client(ctx, entry)
            data = await read_file(
                client, file_id=reference.file_id, include_comments=include_comments
            )
            shown = None
            if wants_image:
                image = await download_image(client, file_id=reference.file_id)
            if image is not None:
                content, media_type = image
                try:
                    # Kept as a hidden File on the conversation so the tool row can show it.
                    # An image that can't be kept rolls back alone, and the text still returns.
                    async with ctx.deps.db.begin_nested():
                        saved = await save_tool_result(
                            ctx.deps,
                            tool_name="google_drive_read_file",
                            tool_call_id=ctx.tool_call_id,
                            name="Google Drive image",
                            content=content,
                            content_type=media_type,
                            extension=".png" if media_type == "image/png" else ".jpg",
                        )
                except AppValidationError:
                    image = None
                else:
                    shown = {"file_id": str(saved.file.id), "revision_id": str(saved.revision.id)}
            return IntegrationAuditOutcome({**data, "image": shown}, external_ref=reference.file_id)

        return await run_audited_integration_operation(
            ctx, entry, tool_name="google_drive_read_file", operation="read_file", execute=execute
        )

    output = bounded_output(
        await run_context_targets(
            ctx, binding=DRIVE_BINDING, references=[file], operation=operation
        )
    )
    if image is None:
        return output
    content, media_type = image
    return ToolReturn(
        return_value=[
            output,
            BinaryContent(
                data=content, media_type=media_type, identifier=f"google_drive:{file.file_id}"
            ),
        ],
        metadata={"public_result": output},
    )


DEFINITION = RuntimeToolDefinition(
    name="google_drive_read_file",
    function=google_drive_read_file,
    description=(
        "Reads a Google Doc, Slides deck, PDF, Office file, image, or text file from "
        "Google Drive as plain text written by Google, with a link to the file. For a PNG or "
        "JPEG image, the text is Google's reading of it, and the image itself is attached "
        "when it's under 5 MiB (image is set). Returns at most 64 KiB of text; truncated is "
        "true when the file had more. Google may leave out part of a very large file, and "
        "its text format can change, so quote it but don't rely on its layout. Set "
        "include_comments to read the comment threads too. Read a Google Sheet with "
        "google_drive_get_spreadsheet and google_drive_read_spreadsheet_range instead."
    ),
    provider="google_drive",
    label="Read Google Drive File",
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    default_policy=TOOL_POLICY_AUTO,
    takes_ctx=True,
    timeout=90,
    output_model=DriveFileTextOutput,
    max_public_result_chars=MAX_RESULT_BYTES,
    integration_binding=DRIVE_BINDING,
    availability_check=google_drive_available,
    presentation=ToolPresentation(
        icon="google_drive",
        running_label="Reading Google Drive file",
        completed_label="Read Google Drive file",
        failed_label="Couldn't Read Google Drive File",
        arg_fields=(
            ToolFieldPresentation(
                key="file", label="File", format="entity", entity_kind="google_drive_file"
            ),
            ToolFieldPresentation(
                key="include_comments",
                label="Include Comments",
                format="boolean",
                secondary=True,
            ),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
