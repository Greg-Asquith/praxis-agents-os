# apps/api/services/agents/runtime/tools/native/openai_images.py

"""Direct OpenAI image requests with shared credentials, retries, and metering."""

from collections.abc import Mapping, Sequence
from typing import Literal

from openai import AsyncOpenAI
from openai.types import ImagesResponse
from pydantic_ai import ModelRetry
from pydantic_ai.messages import BinaryContent, BinaryImage
from pydantic_ai.usage import RunUsage

from core.settings import settings
from services.agents.models.utils import (
    openai_data_residency_region,
    provider_api_key,
    retrying_http_client,
)
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.native.images_api import run_images_api_call, source_files

_SIZES = {"1:1": "1024x1024", "2:3": "1024x1536", "3:2": "1536x1024"}


async def run_openai_image(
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
    """Send the supplied prompt directly and return exactly one image."""
    if action not in {"generate", "edit"}:
        raise ModelRetry("OpenAI supports image generation and editing only.")
    if (action == "edit" and len(input_media) != 1) or (action == "generate" and input_media):
        raise ModelRetry("OpenAI editing requires one source image; generation accepts none.")
    client = AsyncOpenAI(
        api_key=provider_api_key("openai"),
        base_url=settings.OPENAI_BASE_URL,
        http_client=retrying_http_client(),
        max_retries=0,
    )
    details: dict[str, str | int] = {
        "action": action,
        "image_model": model,
        "usage_source": "images_api",
        **usage_details,
    }
    if region := openai_data_residency_region():
        details["region"] = region

    async def call(usage: RunUsage) -> ImagesResponse:
        usage.requests = 1
        kwargs = {
            "model": model,
            "prompt": prompt,
            "n": 1,
            "size": _SIZES[aspect_ratio] if aspect_ratio is not None else "auto",
            "output_format": output_format,
        }
        if action == "edit":
            [source] = source_files(input_media)
            response = await client.images.edit(image=source, **kwargs)
        else:
            response = await client.images.generate(moderation="auto", **kwargs)
        for field in ("quality", "size"):
            value = getattr(response, field, None)
            if isinstance(value, str) and value:
                details[f"image_{field}"] = value.lower()
        if response.usage is not None:
            for field in ("input_tokens", "output_tokens"):
                value = getattr(response.usage, field, None)
                if type(value) is int and value >= 0:
                    setattr(usage, field, value)
            for direction in ("input", "output"):
                token_details = getattr(response.usage, f"{direction}_tokens_details", None)
                for modality in ("text", "image"):
                    value = getattr(token_details, f"{modality}_tokens", None)
                    if type(value) is int and value >= 0:
                        details[f"{direction}_{modality}_tokens"] = value
        return response

    return await run_images_api_call(
        deps=deps,
        provider="openai",
        model=model,
        details=details,
        output_format=output_format,
        call=call,
    )
