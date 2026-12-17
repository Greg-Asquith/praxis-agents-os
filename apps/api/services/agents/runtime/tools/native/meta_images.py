# apps/api/services/agents/runtime/tools/native/meta_images.py

"""Muse Image 2 requests through Meta's Model API, metered at its flat price per image."""

from collections.abc import Mapping, Sequence
from typing import Literal

from openai import AsyncOpenAI
from openai.types import ImagesResponse
from pydantic_ai import ModelRetry
from pydantic_ai.messages import BinaryContent, BinaryImage
from pydantic_ai.usage import RunUsage

from services.agents.models.domain import PROVIDER_META
from services.agents.models.utils import provider_api_key, retrying_http_client
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.native.images_api import run_images_api_call, source_files
from services.media.catalogue import MediaModelRoute
from services.media.generation import safety_identifier
from services.media.meta_video import META_API_URL

_MAX_EDIT_IMAGES = 10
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
    route: MediaModelRoute,
    action: str,
    aspect_ratio: str | None,
    input_media: Sequence[BinaryContent],
    output_format: Literal["png", "webp", "jpeg"],
    usage_details: Mapping[str, str],
) -> BinaryImage:
    """Sends one generation or edit request and returns its image."""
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
        base_url=META_API_URL,
        http_client=retrying_http_client(),
        max_retries=0,
    )
    details: dict[str, str | int] = {
        "action": action,
        "image_model": route.model,
        "usage_source": "images_api",
        **usage_details,
    }

    async def call(usage: RunUsage) -> ImagesResponse:
        usage.requests = 1
        kwargs: dict[str, object] = {
            "model": route.model,
            "prompt": prompt,
            "n": 1,
            "output_format": output_format,
            "response_format": "b64_json",
            "extra_body": {"safety_identifier": safety_identifier(deps.user.id)},
        }
        if aspect_ratio is not None:
            kwargs["size"] = _SIZES[aspect_ratio]
        if action == "edit":
            files = source_files(input_media)
            response = await client.images.edit(
                image=files if len(files) > 1 else files[0], **kwargs
            )
        else:
            response = await client.images.generate(**kwargs)
        if response.size:
            details["image_size"] = response.size.lower()
        if response.data:
            # Meta bills each image it returns, and reports no amount.
            details["billed_usd"] = str(route.price("text_to_image"))
        return response

    return await run_images_api_call(
        deps=deps,
        provider=PROVIDER_META,
        model=route.model,
        details=details,
        output_format=output_format,
        call=call,
    )
