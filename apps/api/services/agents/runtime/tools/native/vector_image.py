# apps/api/services/agents/runtime/tools/native/vector_image.py

"""Governed vector image generation: one editable, layered SVG and its PNG preview.

The SVG is cleaned before it's stored, so it holds no scripts, links, or
references outside itself. A person opens it in a design tool to move, restyle,
or retype each named layer.
"""

from typing import Annotated

from pydantic import BaseModel, Field
from pydantic_ai import ModelRetry, RunContext
from pydantic_ai.native_tools import ImageAspectRatio

from core.exceptions.general import AppValidationError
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
from services.agents.runtime.tools.native.google_images import run_google_image
from services.agents.runtime.tools.native.image_generation import resolve_image_model
from services.agents.runtime.tools.registry import runtime_tool
from services.files import write_generated_image
from services.files.svg import SVG_CONTENT_TYPE
from services.media.catalogue import available_media_models, media_catalogue

_ASPECT_RATIOS = tuple(
    dict.fromkeys(
        ratio
        for model in media_catalogue().models
        if "vector_image" in model.tasks
        for ratio in model.limits.aspect_ratios
    )
)


class GenerateVectorImageOutput(BaseModel):
    """Model-visible metadata for one saved SVG and its preview."""

    prompt: str
    name: str
    file_id: str
    revision_id: str
    reference: FileReference
    width: int
    height: int
    size_bytes: int
    media_type: str
    preview_file_id: str | None
    preview_name: str | None
    model: str
    model_provider: str
    image_model: str


@runtime_tool(
    name="generate_vector_image",
    provider="native",
    label="Generate Vector Image",
    code_eligible=False,
    description=(
        "Generate one new image as an editable SVG with named layers and live text, and save "
        "it to workspace Files with a PNG preview. Use it for logos, icons, posters, and "
        "social graphics that someone will edit in a design tool. For photos and other "
        "images that won't be edited by layer, use generate_image. The UI displays the saved "
        "image automatically; do not construct Markdown, data, or attachment URLs for it."
    ),
    effect=TOOL_EFFECT_WRITE,
    effect_scope=TOOL_EFFECT_SCOPE_INTERNAL,
    supports_approval=True,
    supports_auto=True,
    default_policy=TOOL_POLICY_AUTO,
    egress=TOOL_EGRESS_NONE,
    takes_ctx=True,
    timeout=None,
    output_model=GenerateVectorImageOutput,
    availability_check=lambda: bool(available_media_models("vector_image")),
    presentation=ToolPresentation(
        icon="image",
        running_label="Generating a Vector Image",
        completed_label="Generated {name}",
        failed_label="Couldn't Generate the Vector Image",
        approval_title="Generate a Vector Image",
        approval_prompt="The agent wants to generate an editable SVG from this prompt: {prompt}",
        approve_label="Approve & Generate",
        arg_fields=(
            ToolFieldPresentation(
                key="prompt",
                label="Prompt",
                format="multiline",
                editable=True,
                placeholder="Describe the image to generate",
            ),
            ToolFieldPresentation(
                key="aspect_ratio",
                label="Aspect Ratio",
                editable=True,
                options=_ASPECT_RATIOS,
                secondary=True,
            ),
        ),
        result_fields=(
            ToolFieldPresentation(
                key="reference", label="Vector Image", format="entity", entity_kind="file"
            ),
            ToolFieldPresentation(key="size_bytes", label="Size", format="bytes"),
            ToolFieldPresentation(key="width", label="Width", format="number"),
            ToolFieldPresentation(key="height", label="Height", format="number"),
        ),
    ),
)
async def generate_vector_image(
    ctx: RunContext[RuntimeDeps],
    prompt: Annotated[
        str,
        Field(
            description=(
                "Detailed prompt for one new image. Name the parts that should be their own "
                "layers and give any text exactly as it should read."
            )
        ),
    ],
    aspect_ratio: Annotated[
        ImageAspectRatio | None,
        Field(
            description=(
                f"Optional output aspect ratio: {', '.join(_ASPECT_RATIOS)}. "
                "Omit for the model's default."
            )
        ),
    ] = None,
) -> GenerateVectorImageOutput:
    """Generate one layered SVG and persist it with its preview."""
    normalized_prompt = prompt.strip()
    if not normalized_prompt:
        raise ModelRetry("generate_vector_image requires a non-empty prompt.")
    choice = resolve_image_model(None, "vector_image")
    ratios = choice.model.limits.aspect_ratios
    if aspect_ratio is not None and ratios and aspect_ratio not in ratios:
        raise ModelRetry(
            f"{choice.model.label} supports aspect ratios {', '.join(ratios)}. "
            "Choose one of those or omit aspect_ratio."
        )
    images = await run_google_image(
        deps=ctx.deps,
        prompt=normalized_prompt,
        model=choice.spec.model,
        action="vector",
        aspect_ratio=aspect_ratio,
        usage_details=choice.usage_details,
    )
    vector = next((image for image in images if image.media_type == SVG_CONTENT_TYPE), None)
    if vector is None:
        raise ModelRetry(
            "The image provider returned no SVG, so nothing was saved. Try again, or use "
            "generate_image for a flat image."
        )
    preview = next((image for image in images if image.media_type != SVG_CONTENT_TYPE), None)
    saved = {
        "workspace": ctx.deps.workspace,
        "agent": ctx.deps.agent,
        "prompt": normalized_prompt,
        "source": "native_vector_image",
        "conversation_id": ctx.deps.conversation.id,
        "requested_by_user_id": ctx.deps.user.id,
    }
    try:
        stored = await write_generated_image(
            ctx.deps.db, content=vector.data, media_type=vector.media_type, **saved
        )
        stored_preview = (
            await write_generated_image(
                ctx.deps.db, content=preview.data, media_type=preview.media_type, **saved
            )
            if preview is not None
            else None
        )
    except AppValidationError as exc:
        raise ModelRetry(exc.message) from exc
    return GenerateVectorImageOutput(
        prompt=normalized_prompt,
        name=stored.name,
        file_id=str(stored.file_id),
        revision_id=str(stored.revision_id),
        reference=FileReference(
            entity_id=stored.file_id,
            label=stored.name,
            description=f"Vector image · {stored.width}x{stored.height}",
        ),
        width=stored.width,
        height=stored.height,
        size_bytes=stored.size_bytes,
        media_type=stored.content_type,
        preview_file_id=str(stored_preview.file_id) if stored_preview else None,
        preview_name=stored_preview.name if stored_preview else None,
        model=choice.model.id,
        model_provider=choice.spec.provider,
        image_model=choice.spec.model,
    )
