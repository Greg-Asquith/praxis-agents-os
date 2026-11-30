# apps/api/services/agents/runtime/tools/native/runway_images.py

"""Image generation and editing through Runway's text-to-image tasks, metered by Runway's charge."""

from collections.abc import Mapping, Sequence

from pydantic_ai import ModelRetry, ToolFailed
from pydantic_ai.messages import BinaryContent, BinaryImage
from pydantic_ai.native_tools import ImageAspectRatio
from pydantic_ai.usage import RunUsage

from core.exceptions.general import AppValidationError
from core.settings import settings
from services.agents.runtime.context import RuntimeDeps
from services.ai_usage.domain import PURPOSE_IMAGE_GENERATION, AIUsageEventData
from services.ai_usage.run_metered_helper import run_metered_helper
from services.files.write_generated_image import generated_image_metadata
from services.media.catalogue import MediaModelRoute
from services.media.runway import RunwayClient, RunwayError, task_failure

# Runway image tasks finish in seconds; one still running after this is cancelled.
RUNWAY_IMAGE_TIMEOUT_SECONDS = 240.0
_RUNWAY_IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})


async def run_runway_image(
    *,
    deps: RuntimeDeps,
    prompt: str,
    route: MediaModelRoute,
    action: str,
    aspect_ratio: ImageAspectRatio | None,
    input_media: Sequence[BinaryContent],
    usage_details: Mapping[str, str],
) -> BinaryImage:
    """Run one Runway image task and return its image, tagged with the task ID."""
    if action not in {"generate", "edit"}:
        raise ModelRetry("Runway supports image generation and editing only.")
    if action == "edit" and not input_media:
        raise ModelRetry("Image editing requires an input image.")
    if any(media.media_type not in _RUNWAY_IMAGE_TYPES for media in input_media):
        raise ModelRetry("Runway accepts PNG, JPEG, and WebP images. Convert the source image.")
    details: dict[str, str] = {"action": action, "image_model": route.model, **usage_details}

    async def call(usage: RunUsage) -> BinaryImage:
        usage.requests = 1
        async with RunwayClient() as client:
            body = {
                **route.parameters,
                "model": route.model,
                "promptText": prompt,
                "ratio": _ratio(route, aspect_ratio, input_media),
            }
            if input_media:
                body["referenceImages"] = [
                    {"uri": await client.input_uri(media.data, media.media_type)}
                    for media in input_media
                ]
            task_id = await client.submit("/v1/text_to_image", body)
            details["provider_task_id"] = task_id
            task = await client.wait(task_id, timeout_seconds=RUNWAY_IMAGE_TIMEOUT_SECONDS)
            # Runway charges some refusals, so the ledger takes whatever it reports.
            if task.cost_usd is not None:
                details["billed_usd"] = str(task.cost_usd)
            if task.status != "SUCCEEDED" or not task.output:
                raise task_failure(task)
            if len(task.output) > 1:
                raise ModelRetry(
                    "The image provider returned multiple images, so none were saved. Try again."
                )
            output = await client.download(task.output[0], max_bytes=settings.MAX_FILE_SIZE_IMAGE)
        return BinaryImage(
            data=output.content,
            media_type=output.media_type or "image/png",
            vendor_metadata={"provider_task_id": task_id},
        )

    try:
        return await run_metered_helper(
            AIUsageEventData(
                workspace_id=deps.workspace.id,
                provider="runway",
                model=route.model,
                purpose=PURPOSE_IMAGE_GENERATION,
                agent_id=deps.agent.id,
                user_id=deps.user.id,
                run_id=deps.run.id,
                conversation_id=deps.conversation.id,
                details=details,
            ),
            call,
        )
    except RunwayError as exc:
        if exc.refused:
            raise ModelRetry(exc.message) from exc
        raise ToolFailed(exc.message) from exc


def _ratio(
    route: MediaModelRoute,
    aspect_ratio: ImageAspectRatio | None,
    input_media: Sequence[BinaryContent],
) -> str:
    """Return Runway's size for the asked shape, else the source image's, else square."""
    if aspect_ratio is not None:
        return route.ratios[aspect_ratio]
    square = route.ratios.get("1:1") or next(iter(route.ratios.values()))
    if not input_media:
        return square
    try:
        _, _, width, height = generated_image_metadata(input_media[0].data)
    except AppValidationError:
        return square
    closest = min(route.ratios, key=lambda ratio: abs(_shape(ratio) - width / height))
    return route.ratios[closest]


def _shape(ratio: str) -> float:
    width, height = ratio.split(":")
    return int(width) / int(height)
