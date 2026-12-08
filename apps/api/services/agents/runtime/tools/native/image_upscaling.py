# apps/api/services/agents/runtime/tools/native/image_upscaling.py

"""Governed image upscaling with the media catalogue's image models."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field
from pydantic_ai import ModelRetry, RunContext

from core.exceptions.general import AppValidationError
from core.settings import settings
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.entity_references.domain import FileReference
from services.agents.runtime.tools import (
    TOOL_EFFECT_SCOPE_INTERNAL,
    TOOL_EFFECT_WRITE,
    TOOL_EGRESS_NONE,
    TOOL_POLICY_AUTO,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.agents.runtime.tools.media_inputs import load_workspace_media_inputs
from services.agents.runtime.tools.native.google_images import run_google_image
from services.agents.runtime.tools.native.image_generation import (
    check_image_options,
    resolve_image_model,
)
from services.agents.runtime.tools.registry import runtime_tool
from services.files import write_generated_image
from services.files.contract import FileCategory
from services.files.resolve_chat_attachments import IMAGE_MEDIA_TYPES
from services.media.catalogue import available_media_models

UPSCALE_SIZES = ("2K", "4K", "8K")


class UpscaleImageOutput(BaseModel):
    """Model-visible metadata for one upscaled workspace image."""

    input_file_id: str
    input_revision_id: str
    input_name: str
    size: str
    name: str
    file_id: str
    revision_id: str
    reference: FileReference
    width: int
    height: int
    size_bytes: int
    media_type: str
    model: str
    model_provider: str
    image_model: str


@runtime_tool(
    name="upscale_image",
    provider="native",
    label="Upscale Image",
    code_eligible=False,
    description=(
        "Enlarge one workspace image to a higher resolution, keeping its content and shape, "
        "and save the result to workspace Files as a new image. Use it to make an image "
        "sharp enough for print or large screens. The UI displays the saved image "
        "automatically; do not construct Markdown, data, or attachment URLs for it."
    ),
    effect=TOOL_EFFECT_WRITE,
    effect_scope=TOOL_EFFECT_SCOPE_INTERNAL,
    supports_approval=True,
    supports_auto=True,
    default_policy=TOOL_POLICY_AUTO,
    egress=TOOL_EGRESS_NONE,
    takes_ctx=True,
    timeout=None,
    output_model=UpscaleImageOutput,
    availability_check=lambda: bool(available_media_models("upscale_image")),
    presentation=ToolPresentation(
        icon="image",
        running_label="Upscaling an Image",
        completed_label="Upscaled {name}",
        failed_label="Couldn't Upscale the Image",
        approval_title="Upscale an Image",
        approval_prompt="The agent wants to enlarge {file_id} to {size}.",
        approve_label="Approve & Upscale",
        arg_fields=(
            ToolFieldPresentation(
                key="file_id", label="Source Image", format="entity", entity_kind="file"
            ),
            ToolFieldPresentation(key="size", label="Size", editable=True, options=UPSCALE_SIZES),
        ),
        result_fields=(
            ToolFieldPresentation(
                key="reference", label="Upscaled Image", format="entity", entity_kind="file"
            ),
            ToolFieldPresentation(key="size_bytes", label="Size", format="bytes"),
            ToolFieldPresentation(key="width", label="Width", format="number"),
            ToolFieldPresentation(key="height", label="Height", format="number"),
        ),
    ),
)
async def upscale_image(
    ctx: RunContext[RuntimeDeps],
    file_id: Annotated[FileReference, Field(description="Current workspace image to enlarge.")],
    size: Annotated[
        Literal["2K", "4K", "8K"],
        Field(
            description=(
                "Output size. 2K is about 2,048 pixels on the long side, 4K about 4,096, and "
                "8K about 8,192. 8K needs a source of at least 2K and costs about ten times 1K."
            )
        ),
    ] = "4K",
) -> UpscaleImageOutput:
    """Enlarge one governed workspace image and persist the result."""
    choice = resolve_image_model(None, "upscale_image")
    check_image_options(choice, size=size, transparent_background=False)
    [source] = await load_workspace_media_inputs(
        ctx,
        [file_id],
        category=FileCategory.IMAGE,
        allowed_media_types=IMAGE_MEDIA_TYPES,
        tool_name="upscale_image",
        kind_label="image",
        max_total_bytes=settings.NATIVE_IMAGE_EDITING_MAX_INPUT_BYTES,
    )
    await ctx.deps.db.commit()
    images = await run_google_image(
        deps=ctx.deps,
        prompt="",
        model=choice.spec.model,
        action="upscale",
        size=size,
        input_media=(source.content,),
        usage_details=choice.usage_details,
    )
    if len(images) != 1:
        raise ModelRetry("The image provider returned several images, so none were saved.")
    try:
        stored = await write_generated_image(
            ctx.deps.db,
            workspace=ctx.deps.workspace,
            agent=ctx.deps.agent,
            prompt=f"{source.name.rsplit('.', 1)[0]} {size}",
            content=images[0].data,
            media_type=images[0].media_type,
            source="native_image_upscaling",
            input_file_ids=(source.file_id,),
            input_revision_ids=(source.revision_id,),
            conversation_id=ctx.deps.conversation.id,
            requested_by_user_id=ctx.deps.user.id,
        )
    except AppValidationError as exc:
        raise ModelRetry(exc.message) from exc
    return UpscaleImageOutput(
        input_file_id=str(source.file_id),
        input_revision_id=str(source.revision_id),
        input_name=source.name,
        size=size,
        name=stored.name,
        file_id=str(stored.file_id),
        revision_id=str(stored.revision_id),
        reference=FileReference(
            entity_id=stored.file_id,
            label=stored.name,
            description=f"Image · {stored.width}x{stored.height} · {stored.size_bytes:,} bytes",
        ),
        width=stored.width,
        height=stored.height,
        size_bytes=stored.size_bytes,
        media_type=stored.content_type,
        model=choice.model.id,
        model_provider=choice.spec.provider,
        image_model=choice.spec.model,
    )
