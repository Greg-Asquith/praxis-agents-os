# apps/api/integrations/google_drive/tools/create_file.py

"""Creates a Google Doc, Sheet, Slides deck, folder, or uploaded file in Google Drive."""

from typing import Annotated, Any

from pydantic import Field
from pydantic_ai import ModelRetry, RunContext

from core.exceptions.general import NotFoundError
from core.exceptions.integration import IntegrationError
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
from services.integrations.approved_display_args import approved_display_args
from services.integrations.files import (
    FileReference,
    pinned_files,
    read_pinned_file_source,
    require_pinned_file,
    resolve_workspace_file_source,
)
from services.integrations.write_inputs import model_input, validate_text

from ..client import PROVIDER_KEY
from ..operations.create_file import (
    MAX_UPLOAD_BYTES,
    TEXT_TYPES,
    NewFileKind,
    create_arguments,
    create_file,
)
from ..references import GoogleDriveFileReference
from .schemas import DriveWriteOutput
from .utils import RESULTS_FIELD, google_drive_available
from .writes import DRIVE_WRITE_BINDING, DriveWrite, folder_id, run_drive_write, write_entry

MAX_TEXT_CHARS = 100_000
_OPERATION = "create_file"


async def google_drive_create_file(
    ctx: RunContext[RuntimeDeps],
    title: Annotated[str, Field(min_length=1, max_length=255)],
    kind: Annotated[
        NewFileKind,
        Field(description="What to create. upload sends a workspace File as it is."),
    ],
    folder: Annotated[
        GoogleDriveFileReference | None,
        Field(
            description="Folder reference from a Google Drive search or list. Default: My Drive."
        ),
    ] = None,
    text: Annotated[
        str | None,
        Field(
            max_length=MAX_TEXT_CHARS,
            description="Plain text for a document, or CSV for a spreadsheet. Leave out for an empty one.",
        ),
    ] = None,
    source: Annotated[
        FileReference | None,
        Field(description="Workspace File to upload. Required for upload, and only used there."),
    ] = None,
) -> dict:
    title = model_input(lambda: validate_text(" ".join(title.split())))
    if not title:
        raise ModelRetry("Give the new file a title.")
    _check_content(kind, text, source)
    parent_id = folder_id(folder)
    entry = write_entry(ctx.deps, folder)
    upload = await _upload(ctx, source) if source is not None else None
    arguments = create_arguments(
        title=title, kind=kind, parent_id=parent_id, text=text, upload=upload
    )

    async def send(client, answer):
        return await create_file(
            client, account_id=entry.external_id, arguments=arguments, answer=answer
        )

    return await run_drive_write(
        ctx,
        entry=entry,
        write=DriveWrite(
            action="create",
            fields={
                "kind": kind,
                "parent_id": parent_id,
                "text_chars": len(text or ""),
                "source_file_id": str(source.entity_id) if source else None,
                "size_bytes": len(upload[0]) if upload else None,
            },
            send=send,
            title=title,
            parent_id=parent_id or "root",
        ),
    )


def _check_content(kind: str, text: str | None, source: FileReference | None) -> None:
    if text is not None and kind not in TEXT_TYPES:
        raise ModelRetry("Text goes only into a document or a spreadsheet. Leave text out.")
    if text is not None:
        model_input(lambda: validate_text(text))
    if (kind == "upload") != (source is not None):
        raise ModelRetry(
            "Give a workspace File as source when kind is upload, and only then."
            if source is not None
            else "Choose the workspace File to upload as source."
        )


async def _upload(ctx: RunContext[RuntimeDeps], source: FileReference) -> tuple[bytes, str]:
    """Reads the File to upload, pinned to the revision the approver saw when there was one."""
    file, revision = await _source(ctx.deps, source)
    if ctx.tool_call_approved:
        require_pinned_file(
            _file_details(file, revision),
            pinned_files(approved_display_args(ctx)).get(str(file.id)),
            provider_key=PROVIDER_KEY,
            operation=_OPERATION,
        )
    try:
        data = await read_pinned_file_source(
            revision, provider_key=PROVIDER_KEY, operation=_OPERATION
        )
    except IntegrationError as exc:
        raise ModelRetry(exc.user_message) from None
    return data, revision.content_type


async def _source(deps: RuntimeDeps, source: FileReference):
    try:
        file, revision = await resolve_workspace_file_source(
            deps.db, workspace_id=deps.workspace.id, file_id=source.entity_id
        )
    except NotFoundError:
        raise ModelRetry("Choose an available File in this workspace.") from None
    if revision.size_bytes == 0:
        raise ModelRetry("That File is empty. Choose a File with content.")
    if revision.size_bytes > MAX_UPLOAD_BYTES:
        raise ModelRetry("That File is over the 20 MiB limit for uploading to Google Drive.")
    return file, revision


def _file_details(file, revision) -> dict[str, Any]:
    return {
        "file_id": str(file.id),
        "revision_id": str(revision.id),
        "content_hash": revision.content_hash,
        "name": file.name,
        "content_type": revision.content_type,
        "size_bytes": revision.size_bytes,
    }


async def _display_args(deps: RuntimeDeps, args: dict[str, Any]) -> dict[str, Any]:
    """Pins an upload's File revision, so an approved upload sends what the approver saw."""
    if not args.get("source"):
        return args
    source = FileReference.model_validate(args["source"])
    return {**args, "_files": [_file_details(*await _source(deps, source))]}


DEFINITION = RuntimeToolDefinition(
    name="google_drive_create_file",
    function=google_drive_create_file,
    description=(
        "Creates a Google Doc, Sheet, or Slides deck, a folder, or an uploaded copy of a "
        "workspace File in the connected Google Drive, in My Drive or a chosen folder. A "
        "document can start with plain text and a spreadsheet with CSV rows; otherwise it "
        "starts empty. Google converts uploaded Word, Excel, and PowerPoint files to its own "
        "types. An upload is at most 20 MiB. Returns the new file's reference and link. "
        "Google may ask the person to confirm first. Not retried: when Google's reply is "
        "lost, the result lists possible matches to check before trying again."
    ),
    provider="google_drive",
    label="Create Google Drive File",
    effect=TOOL_EFFECT_WRITE,
    effect_scope=TOOL_EFFECT_SCOPE_EXTERNAL,
    egress=TOOL_EGRESS_EXTERNAL_WRITE,
    default_policy=TOOL_POLICY_AUTO,
    supports_auto=True,
    supports_approval=True,
    takes_ctx=True,
    timeout=120,
    output_model=DriveWriteOutput,
    integration_binding=DRIVE_WRITE_BINDING,
    availability_check=google_drive_available,
    approval_display_args=_display_args,
    presentation=ToolPresentation(
        icon="google_drive",
        running_label="Creating a Google Drive file",
        completed_label="Created a Google Drive file",
        failed_label="Couldn't Create Google Drive File",
        approval_title="Create Google Drive File",
        approval_prompt="Create this in Google Drive. Nothing already in Drive changes.",
        approve_label="Approve & Create",
        arg_fields=(
            ToolFieldPresentation(key="title", label="Title", editable=True),
            ToolFieldPresentation(key="kind", label="Kind"),
            ToolFieldPresentation(
                key="folder",
                label="Folder",
                format="entity",
                editable=True,
                secondary=True,
                entity_kind="google_drive_file",
            ),
            ToolFieldPresentation(
                key="text", label="Text", format="multiline", editable=True, secondary=True
            ),
            ToolFieldPresentation(key="source", label="File", format="entity", entity_kind="file"),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
