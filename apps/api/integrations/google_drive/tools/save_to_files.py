# apps/api/integrations/google_drive/tools/save_to_files.py

"""Saves a copy of one Google Drive file as a workspace File."""

from typing import Annotated

from pydantic import Field
from pydantic_ai import ModelRetry, RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_SCOPE_INTERNAL,
    TOOL_EFFECT_WRITE,
    TOOL_EGRESS_PROVIDER_QUERY,
    TOOL_POLICY_AUTO,
    RuntimeToolDefinition,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.audit_events import (
    IntegrationOperationIntent,
    IntegrationOperationIntentGroup,
    IntegrationOperationTarget,
    PendingIntegrationOperationDetail,
    terminal_applied_operation_detail,
)
from services.integrations.context.targeted import run_context_targets
from services.integrations.files import FileReference
from services.integrations.files.create_copy import create_copy
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)

from ..operations.download_file import (
    SAVE_REPLY_BYTES,
    UNSUPPORTED_MESSAGE,
    download_file,
    saved_type,
)
from ..operations.utils import untrusted
from ..references import GoogleDriveFileReference
from .schemas import DriveSavedFile, DriveSavedFileOutput
from .utils import (
    DRIVE_BINDING,
    RESULTS_FIELD,
    bounded_output,
    drive_client,
    google_drive_available,
)


async def google_drive_save_to_files(
    ctx: RunContext[RuntimeDeps],
    file: Annotated[
        GoogleDriveFileReference,
        Field(description="File reference returned by a Google Drive search or list."),
    ],
    folder: Annotated[
        str | None,
        Field(max_length=255, description="Files folder to save into, created if needed."),
    ] = None,
) -> dict:
    if file.mime_type is not None and saved_type(file.mime_type) is None:
        raise ModelRetry(UNSUPPORTED_MESSAGE)

    async def operation(entry, references):
        reference = references[0]

        async def execute():
            client = drive_client(ctx, entry, max_response_bytes=SAVE_REPLY_BYTES)
            source, content, content_type = await download_file(
                client, account_id=entry.external_id, file_id=reference.file_id
            )
            saved = await create_copy(
                ctx.deps.db,
                workspace=ctx.deps.workspace,
                user=ctx.deps.user,
                conversation_id=ctx.deps.conversation.id,
                agent=ctx.deps.agent,
                name=source["name"].content or "Google Drive file",
                content=content,
                content_type=content_type,
                folder=folder,
            )
            source_ref = f"{entry.external_id}:{reference.file_id}"
            detail = terminal_applied_operation_detail(
                PendingIntegrationOperationDetail(
                    target=IntegrationOperationTarget(
                        entity_type="google_drive_file",
                        external_id=reference.file_id,
                        attributes={"account_id": entry.external_id},
                    ),
                    intent_groups=[
                        IntegrationOperationIntentGroup(
                            key="save_to_files",
                            action="save_to_files",
                            entity_type="file",
                            items=[IntegrationOperationIntent(fields={"source": source_ref})],
                        )
                    ],
                ),
                external_ref=str(saved.file.id),
            )
            detail.outcome_groups[0].outcomes[0].effects[0].fields.update(
                source=source_ref,
                content_type=content_type,
                file_id=str(saved.file.id),
                revision_id=str(saved.revision.id),
            )
            result = DriveSavedFile(
                reference=FileReference(entity_id=saved.file.id, label="Saved Google Drive file"),
                file_id=saved.file.id,
                revision_id=saved.revision.id,
                name=untrusted(reference.file_id, saved.file.name),
                content_type=content_type,
                size_bytes=saved.bytes_written,
                source=source,
            )
            return IntegrationAuditOutcome(
                result.model_dump(), external_ref=source_ref, operation_detail=detail
            )

        # A failed save rolls back its File alone, so other work in the run is kept.
        async with ctx.deps.db.begin_nested():
            return await run_audited_integration_operation(
                ctx,
                entry,
                tool_name="google_drive_save_to_files",
                operation="save_to_files",
                execute=execute,
            )

    return bounded_output(
        await run_context_targets(
            ctx, binding=DRIVE_BINDING, references=[file], operation=operation
        )
    )


DEFINITION = RuntimeToolDefinition(
    name="google_drive_save_to_files",
    function=google_drive_save_to_files,
    description=(
        "Saves a copy of one Google Drive file as a new workspace File, up to 20 MiB. Google "
        "Docs save as Word documents, Sheets as Excel workbooks, and Slides decks as "
        "PowerPoint presentations; PDFs, Office files, images, video, audio, and text files "
        "keep their own type. Folders, forms, and shortcuts can't be saved. Optionally saves "
        "into a named Files folder, creating it if needed. Returns a File reference for the "
        "document tools, which read exact content that google_drive_read_file only "
        "summarises. The file's bytes stay out of model context, and the Drive file is "
        "unchanged."
    ),
    provider="google_drive",
    label="Save Google Drive File to Files",
    effect=TOOL_EFFECT_WRITE,
    effect_scope=TOOL_EFFECT_SCOPE_INTERNAL,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    default_policy=TOOL_POLICY_AUTO,
    supports_auto=True,
    supports_approval=True,
    takes_ctx=True,
    timeout=300,
    output_model=DriveSavedFileOutput,
    integration_binding=DRIVE_BINDING,
    availability_check=google_drive_available,
    presentation=ToolPresentation(
        icon="google_drive",
        running_label="Saving Google Drive file to Files",
        completed_label="Saved Google Drive file to Files",
        failed_label="Couldn't Save Google Drive File to Files",
        approval_title="Save Google Drive File to Files",
        approval_prompt="Save a copy of this Google Drive file in your workspace Files.",
        approve_label="Approve & Save",
        arg_fields=(
            ToolFieldPresentation(
                key="file", label="File", format="entity", entity_kind="google_drive_file"
            ),
            ToolFieldPresentation(key="folder", label="Folder", editable=True, secondary=True),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
