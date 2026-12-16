# apps/api/services/agents/runtime/tools/native/meta_images.py

"""Direct Meta Model API image generation and editing (`muse-image-2.0`)."""

import base64
import binascii
import logging
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Literal

from pydantic_ai import ModelRetry, ToolFailed
from pydantic_ai.messages import BinaryContent, BinaryImage
from pydantic_ai.usage import RunUsage

from core.settings import settings
from services.agents.models.domain import PROVIDER_META
from services.agents.models.utils import provider_api_key, retrying_http_client
from services.agents.runtime.context import RuntimeDeps
from services.ai_usage.domain import PURPOSE_IMAGE_GENERATION, AIUsageEventData
from services.ai_usage.run_metered_helper import run_metered_helper
from services.media.meta_video import meta_safety_identifier

if TYPE_CHECKING:
    from openai.types import ImagesResponse

logger = logging.getLogger(__name__)

META_API_BASE_URL = "https://api.meta.ai/v1"
_MAX_EDIT_IMAGES = 10
_USD_PER_IMAGE = "0.01"
_IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})
# Pixel sizes within Meta's 1:4 to 4:1 ratio and 262,144 to 4,608,000 pixel limits.
_SIZES = {
    "1:1": "1024x1024",
    "16:9": "1280x720",
    "9:16": "720x1280",
    "4:3": "1280x960",
    "3:4": "960x1280",
    "3:2": "1536x1024",
    "2:3": "1024x1536",
    "5:4": "1280x1024",
    "4:5": "1024x1280",
    "21:9": "1680x720",
    "4:1": "2048x512",
    "1:4": "512x2048",
}


async def run_meta_image(
    *,
    deps: RuntimeDeps,
    prompt: str,
    model: str,
    action: str,
    aspect_ratio: str | None,
    input_media: Sequence[BinaryContent],
    output_format: Literal["png", "webp", "jpeg"],
    usage_details: Mapping[str, str],
) -> BinaryImage:
    """Sends one image generation or edit request to Meta's Model API and returns the image."""
    from openai import APIError, AsyncOpenAI

    if action not in {"generate", "edit"}:
        raise ModelRetry("Meta supports image generation and editing only.")
    if action == "generate" and input_media:
        raise ModelRetry("Meta image generation accepts no source images.")
    if action == "edit" and not (1 <= len(input_media) <= _MAX_EDIT_IMAGES):
        raise ModelRetry(f"Meta image editing accepts 1 to {_MAX_EDIT_IMAGES} source images.")
    if any(media.media_type not in _IMAGE_TYPES for media in input_media):
        raise ModelRetry("Meta accepts PNG, JPEG, and WebP images. Convert the source image.")

    client = AsyncOpenAI(
        api_key=provider_api_key(PROVIDER_META),
        base_url=META_API_BASE_URL,
        http_client=retrying_http_client(),
        max_retries=0,
    )
    details: dict[str, str | int] = {
        "action": action,
        "image_model": model,
        "usage_source": "images_api",
        **usage_details,
    }
    safety_id = meta_safety_identifier(deps.user.id)

    async def call(usage: RunUsage) -> "ImagesResponse":
        usage.requests = 1
        kwargs: dict[str, object] = {
            "model": model,
            "prompt": prompt,
            "n": 1,
            "output_format": output_format,
            "response_format": "b64_json",
            "extra_body": {"safety_identifier": safety_id},
        }
        if aspect_ratio is not None:
            kwargs["size"] = _SIZES[aspect_ratio]
        if action == "edit":
            files = [
                (
                    f"source_{index}.{source.media_type.split('/')[-1]}",
                    source.data,
                    source.media_type,
                )
                for index, source in enumerate(input_media, start=1)
            ]
            response = await client.images.edit(
                image=files if len(files) > 1 else files[0], **kwargs
            )
        else:
            response = await client.images.generate(**kwargs)
        size = getattr(response, "size", None)
        if isinstance(size, str) and size:
            details["image_size"] = size.lower()
        if response.data:
            # Meta bills $0.01 per successfully generated image; blocked/failed calls aren't billed.
            details["billed_usd"] = _USD_PER_IMAGE
        return response

    try:
        response = await run_metered_helper(
            AIUsageEventData(
                workspace_id=deps.workspace.id,
                provider=PROVIDER_META,
                model=model,
                purpose=PURPOSE_IMAGE_GENERATION,
                agent_id=deps.agent.id,
                user_id=deps.user.id,
                run_id=deps.run.id,
                conversation_id=deps.conversation.id,
                details=details,
            ),
            call,
        )
    except APIError as exc:
        logger.warning(
            "Meta image request failed",
            extra={"model": model, "status_code": getattr(exc, "status_code", None)},
        )
        if exc.code in ("moderation_blocked", "content_policy_violation"):
            raise ModelRetry(
                "The image provider declined this prompt under its content policy. "
                "Revise the prompt or input images and try again."
            ) from exc
        raise ToolFailed(
            "The image provider could not complete the request. Try again or choose another model."
        ) from exc

    images = response.data or []
    if len(images) > 1:
        raise ModelRetry(
            "The image provider returned multiple images, so none were saved. Try again."
        )
    if not images or not images[0].b64_json:
        raise ModelRetry("The image provider completed without returning an image. Try again.")
    encoded = images[0].b64_json
    if len(encoded) > 4 * ((settings.MAX_FILE_SIZE_IMAGE + 2) // 3):
        raise ModelRetry("The generated image exceeds the file size limit.")
    try:
        content = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ModelRetry("The image provider returned invalid image data. Try again.") from exc
    if len(content) > settings.MAX_FILE_SIZE_IMAGE:
        raise ModelRetry("The generated image exceeds the file size limit.")
    returned_format = getattr(response, "output_format", None) or output_format
    return BinaryImage(data=content, media_type=f"image/{returned_format}")
