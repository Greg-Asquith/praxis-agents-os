# apps/api/services/agents/runtime/tools/native/images_api.py

"""Metering, errors, and decoding shared by providers that serve OpenAI's Images API."""

import base64
import binascii
import logging
from collections.abc import Awaitable, Callable, Sequence

from openai import APIError
from openai.types import ImagesResponse
from pydantic_ai import ModelRetry, ToolFailed
from pydantic_ai.messages import BinaryContent, BinaryImage
from pydantic_ai.usage import RunUsage

from core.settings import settings
from services.agents.runtime.context import RuntimeDeps
from services.ai_usage.domain import PURPOSE_IMAGE_GENERATION, AIUsageEventData
from services.ai_usage.run_metered_helper import run_metered_helper

logger = logging.getLogger(__name__)


def source_files(input_media: Sequence[BinaryContent]) -> list[tuple[str, bytes, str]]:
    """Returns the source images of an edit as upload parts, numbered in order."""
    return [
        (f"source_{index}.{media.media_type.split('/')[-1]}", media.data, media.media_type)
        for index, media in enumerate(input_media, start=1)
    ]


async def run_images_api_call(
    *,
    deps: RuntimeDeps,
    provider: str,
    model: str,
    details: dict[str, str | int],
    output_format: str,
    call: Callable[[RunUsage], Awaitable[ImagesResponse]],
) -> BinaryImage:
    """Meters one request, including what ``call`` adds to ``details``, and returns its image."""
    try:
        response = await run_metered_helper(
            AIUsageEventData(
                workspace_id=deps.workspace.id,
                provider=provider,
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
            "Image request failed",
            extra={
                "provider": provider,
                "model": model,
                "status_code": getattr(exc, "status_code", None),
            },
        )
        if exc.code in ("moderation_blocked", "content_policy_violation"):
            raise ModelRetry(
                "The image provider declined this prompt under its content policy. "
                "Revise the prompt or source images and try again."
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
    return BinaryImage(data=content, media_type=f"image/{response.output_format or output_format}")
