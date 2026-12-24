# apps/api/services/media/runway_video.py

"""Video generation and editing through Runway's tasks, for the catalogue's models on the
Runway route.

``start`` or ``start_edit`` sends one task and returns its ID, which the tool commits before
``wait`` polls. A wait the tool call abandons, or one that loses Runway, leaves the task
running, so the open-record sweep can still save the clip it paid for; only a task past the
deadline is cancelled. Clips come back as signed links, copied at once, and each call reports
what Runway charged.
"""

from services.media.catalogue import MediaModelRoute, media_catalogue
from services.media.generation import (
    GeneratedVideo,
    VideoEditRequest,
    VideoGenerationError,
    VideoGenerationRequest,
    VideoReference,
)
from services.media.runway import (
    RunwayClient,
    RunwayError,
    RunwayLostContactError,
    RunwayOutputTooLargeError,
    RunwayTask,
    task_failure,
)

# Models that read an image only as the clip's opening frame, through image-to-video.
_FIRST_FRAME_MODELS = frozenset({"gen4.5", "kling_4_5"})
# What each model needs to edit its input in place, beside the instruction and clip:
# Seedance edits only in its edit mode, and Kling sizes the output from the source.
_EDIT_FIELDS: dict[str, tuple[str, dict[str, str]]] = {
    "aleph2": ("videoUri", {}),
    "kling_4": ("videoUri", {}),
    "seedance2_5": ("promptVideo", {"mode": "edit", "duration": "auto"}),
    "seedance2_6": ("promptVideo", {"mode": "edit", "duration": "auto"}),
}


class RunwayVideoBackend:
    """Generates clips with a Runway-served model, and edits uploaded clips."""

    async def start(self, request: VideoGenerationRequest) -> str:
        route = _runway_route(request.provider_model)
        body: dict[str, object] = {
            **route.parameters,
            "model": route.model,
            "promptText": request.prompt,
            "ratio": route.ratios_by_resolution[request.resolution][request.aspect_ratio],
            "duration": request.duration_seconds,
        }
        path = "/v1/text_to_video"
        try:
            async with RunwayClient() as client:
                images = [item for item in request.references if item.kind == "image"]
                clips = [item for item in request.references if item.kind == "video"]
                if images and route.model in _FIRST_FRAME_MODELS:
                    path = "/v1/image_to_video"
                    body["promptImage"] = [
                        {"uri": await _uri(client, images[0]), "position": "first"}
                    ]
                    if route.model == "kling_4_5":
                        # The opening frame sets the shape, so Kling 4.5 takes no pixel size.
                        body["ratio"] = f"auto_{request.resolution}"
                elif images:
                    body["references"] = [{"uri": await _uri(client, item)} for item in images]
                if clips:
                    body["referenceVideos"] = [
                        {"type": "video", "uri": await _uri(client, item)} for item in clips
                    ]
                return await client.submit(path, body)
        except RunwayError as exc:
            raise VideoGenerationError(exc.message, refused=exc.refused) from exc

    async def start_edit(self, request: VideoEditRequest) -> str:
        # Runway keeps no clip to chain from, so every edit uploads its source.
        if request.video is None:
            raise ValueError("A Runway edit needs the clip.")
        route = _runway_route(request.provider_model)
        if route.model not in _EDIT_FIELDS:
            raise VideoGenerationError(f"{request.provider_model} doesn't edit video on Runway.")
        video_field, fixed = _EDIT_FIELDS[route.model]
        try:
            async with RunwayClient() as client:
                body: dict[str, object] = {
                    **route.parameters,
                    **fixed,
                    "model": route.model,
                    video_field: await client.input_uri(request.video, "video/mp4"),
                    "promptText": request.instruction,
                }
                if route.model == "kling_4":
                    # The source's shape at the nearest resolution Kling makes.
                    body["ratio"] = "auto_720p" if request.resolution == "720p" else "auto_1080p"
                if request.guides:
                    body["keyframes"] = [
                        {"uri": await _uri(client, guide.image), "seconds": guide.seconds}
                        for guide in request.guides
                    ]
                return await client.submit("/v1/video_to_video", body)
        except RunwayError as exc:
            raise VideoGenerationError(exc.message, refused=exc.refused) from exc

    async def wait(
        self,
        provider_model: str,
        external_id: str,
        *,
        timeout_seconds: float,
        max_bytes: int,
    ) -> GeneratedVideo:
        async with RunwayClient() as client:
            try:
                task = await client.wait(external_id, timeout_seconds=timeout_seconds)
            except RunwayError as exc:
                raise VideoGenerationError(
                    exc.message, still_running=isinstance(exc, RunwayLostContactError)
                ) from exc
            try:
                return await _clip(client, task, max_bytes=max_bytes)
            except RunwayError as exc:
                raise VideoGenerationError(exc.message, billed_usd=task.cost_usd) from exc

    async def fetch(
        self, provider_model: str, external_id: str, *, max_bytes: int
    ) -> GeneratedVideo | None:
        try:
            async with RunwayClient() as client:
                task = await client.get_task(external_id)
                if not task.done:
                    return None
                return await _clip(client, task, max_bytes=max_bytes)
        except RunwayError:
            # Reads are free and output links last a day or more, so a later sweep asks again.
            return None


async def _clip(client: RunwayClient, task: RunwayTask, *, max_bytes: int) -> GeneratedVideo:
    """Copy a finished task's clip, or raise its failure with what Runway charged."""
    if task.status != "SUCCEEDED" or len(task.output) != 1:
        failure = task_failure(task)
        raise VideoGenerationError(
            failure.message, refused=failure.refused, billed_usd=task.cost_usd
        )
    try:
        output = await client.download(task.output[0], max_bytes=max_bytes)
    except RunwayOutputTooLargeError as exc:
        raise VideoGenerationError(
            "The clip is too large to save. Try a shorter or lower resolution clip.",
            billed_usd=task.cost_usd,
        ) from exc
    # An MP4 starts with an ftyp box; QuickTime's has the "qt  " brand.
    if output.content[4:8] != b"ftyp" or output.content[8:12] == b"qt  ":
        raise VideoGenerationError(
            "Runway returned a clip that isn't an MP4. Try again.", billed_usd=task.cost_usd
        )
    return GeneratedVideo(
        content=output.content,
        media_type="video/mp4",
        input_tokens=0,
        output_tokens=0,
        thought_summary=None,
        billed_usd=task.cost_usd,
    )


async def _uri(client: RunwayClient, reference: VideoReference) -> str:
    return await client.input_uri(reference.content, reference.media_type)


def _runway_route(provider_model: str) -> MediaModelRoute:
    route = next(
        (
            route
            for model in media_catalogue().models
            for route in model.routes
            if route.route == "runway" and route.model == provider_model
        ),
        None,
    )
    if route is None:
        raise VideoGenerationError(f"{provider_model} isn't a Runway video model.")
    return route
