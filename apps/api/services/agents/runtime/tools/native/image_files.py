# apps/api/services/agents/runtime/tools/native/image_files.py

"""Loading a source image and saving a result, shared by the native image tools."""

from collections.abc import Sequence
from typing import Any

from pydantic_ai import ModelRetry, RunContext
from pydantic_ai.messages import BinaryImage

from core.exceptions.general import AppValidationError
from core.settings import settings
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.entity_references.domain import FileReference
from services.agents.runtime.tools.media_inputs import (
    WorkspaceMediaInput,
    load_workspace_media_inputs,
)
from services.files import write_generated_image
from services.files.contract import FileCategory
from services.files.resolve_chat_attachments import IMAGE_MEDIA_TYPES
from services.files.write_generated_image import GeneratedImageWriteResult


async def load_source_image(
    ctx: RunContext[RuntimeDeps], file_id: FileReference, *, tool_name: str
) -> WorkspaceMediaInput:
    """Load one workspace image as model input, and end the transaction before the paid call."""
    [source] = await load_workspace_media_inputs(
        ctx,
        [file_id],
        category=FileCategory.IMAGE,
        allowed_media_types=IMAGE_MEDIA_TYPES,
        tool_name=tool_name,
        kind_label="image",
        max_total_bytes=settings.NATIVE_IMAGE_EDITING_MAX_INPUT_BYTES,
    )
    await ctx.deps.db.commit()
    return source


async def save_tool_image(
    ctx: RunContext[RuntimeDeps],
    image: BinaryImage,
    *,
    name: str,
    source: str,
    inputs: Sequence[WorkspaceMediaInput] = (),
) -> GeneratedImageWriteResult:
    """Save one image a tool made; one that can't be stored goes back to the model as a retry."""
    try:
        return await write_generated_image(
            ctx.deps.db,
            workspace=ctx.deps.workspace,
            agent=ctx.deps.agent,
            prompt=name,
            content=image.data,
            media_type=image.media_type,
            source=source,
            input_file_ids=tuple(item.file_id for item in inputs),
            input_revision_ids=tuple(item.revision_id for item in inputs),
            conversation_id=ctx.deps.conversation.id,
            requested_by_user_id=ctx.deps.user.id,
            provider_task_id=(image.vendor_metadata or {}).get("provider_task_id"),
        )
    except AppValidationError as exc:
        raise ModelRetry(exc.message) from exc


def saved_image_fields(stored: GeneratedImageWriteResult, *, kind: str = "Image") -> dict[str, Any]:
    """The fields every image tool returns for a File it saved."""
    return {
        "name": stored.name,
        "file_id": str(stored.file_id),
        "revision_id": str(stored.revision_id),
        "reference": FileReference(
            entity_id=stored.file_id,
            label=stored.name,
            description=(f"{kind} · {stored.width}x{stored.height} · {stored.size_bytes:,} bytes"),
        ),
        "width": stored.width,
        "height": stored.height,
        "size_bytes": stored.size_bytes,
        "media_type": stored.content_type,
    }
