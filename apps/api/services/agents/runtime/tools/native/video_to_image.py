# apps/api/services/agents/runtime/tools/native/video_to_image.py

"""Governed Google video-to-image generation from workspace Files.

The shared video input sends the revision by ``gs://`` URI on Vertex with GCS
storage, or through a Files API upload on the Gemini API. Otherwise the video
is inline and bounded by ``NATIVE_VIDEO_TO_IMAGE_MAX_INPUT_BYTES``. The call
uses the catalogue's model for the task, with the same output and refusal
handling as ``generate_image``.
"""

from typing import Annotated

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
from services.agents.runtime.tools.media_inputs import (
    VIDEO_MODEL_TOOL_TIMEOUT_SECONDS,
    load_workspace_video_input,
)
from services.agents.runtime.tools.native.image_generation import (
    resolve_image_model,
    run_native_image_generation,
)
from services.agents.runtime.tools.registry import runtime_tool
from services.agents.runtime.tools.video.utils import progress
from services.files import write_generated_image
from services.media.catalogue import available_media_models


class VideoToImageOutput(BaseModel):
    """Model-visible metadata for one image generated from a video."""

    prompt: str
    input_file_id: str
    input_revision_id: str
    input_name: str
    name: str
    file_id: str
    revision_id: str
    reference: FileReference
    width: int
    height: int
    size_bytes: int
    media_type: str
    model_provider: str
    model: str


@runtime_tool(
    name="generate_image_from_video",
    provider="native",
    label="Generate Image from Video",
    code_eligible=False,
    description=(
        "Generate one still image from the current revision of a workspace video using Google "
        "and save it to workspace Files. The UI displays the saved image automatically; do not "
        "construct Markdown, data, or attachment URLs for it."
    ),
    effect=TOOL_EFFECT_WRITE,
    effect_scope=TOOL_EFFECT_SCOPE_INTERNAL,
    supports_approval=True,
    supports_auto=True,
    default_policy=TOOL_POLICY_AUTO,
    egress=TOOL_EGRESS_NONE,
    takes_ctx=True,
    timeout=VIDEO_MODEL_TOOL_TIMEOUT_SECONDS,
    output_model=VideoToImageOutput,
    availability_check=lambda: bool(available_media_models("video_to_image")),
    presentation=ToolPresentation(
        icon="image",
        running_label="Generating an Image from Video",
        completed_label="Generated {name}",
        failed_label="Couldn't Generate an Image from Video",
        approval_title="Generate an Image from Video",
        approval_prompt=(
            "The agent wants to use {file_id} to generate an image from this prompt: {prompt}"
        ),
        approve_label="Approve & Generate",
        arg_fields=(
            ToolFieldPresentation(
                key="prompt",
                label="Prompt",
                format="multiline",
                editable=True,
                placeholder="Describe the still image to create",
            ),
            ToolFieldPresentation(
                key="file_id",
                label="Source Video",
                format="entity",
                entity_kind="file",
            ),
        ),
        result_fields=(
            ToolFieldPresentation(
                key="reference",
                label="Generated Image",
                format="entity",
                entity_kind="file",
            ),
            ToolFieldPresentation(key="size_bytes", label="Size", format="bytes"),
            ToolFieldPresentation(key="width", label="Width", format="number"),
            ToolFieldPresentation(key="height", label="Height", format="number"),
        ),
    ),
)
async def generate_image_from_video(
    ctx: RunContext[RuntimeDeps],
    prompt: Annotated[
        str,
        Field(description="Detailed prompt for one still image derived from the video."),
    ],
    file_id: Annotated[
        FileReference,
        Field(description="Current workspace video to use as source material."),
    ],
) -> VideoToImageOutput:
    """Generate one image from a governed workspace video and persist it."""
    normalized_prompt = prompt.strip()
    if not normalized_prompt:
        raise ModelRetry("generate_image_from_video requires a non-empty prompt.")

    choice = resolve_image_model(None, "video_to_image")
    stage = progress(ctx)
    await stage("Preparing Video")
    input_media = await load_workspace_video_input(
        ctx,
        file_id,
        tool_name="generate_image_from_video",
        inline_max_bytes=settings.NATIVE_VIDEO_TO_IMAGE_MAX_INPUT_BYTES,
    )
    await ctx.deps.db.commit()
    await stage("Generating Image")
    image = await run_native_image_generation(
        deps=ctx.deps,
        prompt=normalized_prompt,
        aspect_ratio=None,
        model_spec=choice.spec,
        action="video_to_image",
        input_media=(input_media.content,),
        output_format="png",
        usage_details=choice.usage_details,
        route=choice.route,
    )
    try:
        stored = await write_generated_image(
            ctx.deps.db,
            workspace=ctx.deps.workspace,
            agent=ctx.deps.agent,
            prompt=normalized_prompt,
            content=image.data,
            media_type=image.media_type,
            source="native_video_to_image",
            input_file_ids=(input_media.file_id,),
            input_revision_ids=(input_media.revision_id,),
            conversation_id=ctx.deps.conversation.id,
            requested_by_user_id=ctx.deps.user.id,
        )
    except AppValidationError as exc:
        raise ModelRetry(exc.message) from exc

    return VideoToImageOutput(
        prompt=normalized_prompt,
        input_file_id=str(input_media.file_id),
        input_revision_id=str(input_media.revision_id),
        input_name=input_media.name,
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
        model_provider=choice.spec.provider,
        model=choice.spec.model,
    )
