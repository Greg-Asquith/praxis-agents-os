# apps/api/tests/services/media/test_meta_media.py

"""Provider-boundary tests for Meta's Muse Image 2 and Muse Video 2 backends."""

import base64
import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx2
import pytest
from pydantic import SecretStr
from pydantic_ai import ModelRetry
from pydantic_ai.messages import BinaryContent

from core.settings import settings
from models.agent_run import AgentRun
from models.media_generation import MediaGeneration
from services.agents.runtime.tools.native import meta_images
from services.agents.runtime.tools.video import generation
from services.media import meta_video
from services.media.catalogue import MediaModelRoute
from services.media.generation import (
    ChainExpiredError,
    GeneratedVideo,
    VideoEditRequest,
    VideoGenerationError,
    VideoGenerationRequest,
    VideoReference,
    safety_identifier,
)
from services.media.meta_video import MetaVideoBackend

_TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
_IMAGE_ROUTE = MediaModelRoute(route="meta", model="muse-image-2.0", usd_per_image="0.01")
_TINY_MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2"


def _deps():
    return SimpleNamespace(
        workspace=SimpleNamespace(id=uuid4()),
        agent=SimpleNamespace(id=uuid4()),
        user=SimpleNamespace(id=uuid4()),
        run=SimpleNamespace(id=uuid4()),
        conversation=SimpleNamespace(id=uuid4()),
    )


async def test_meta_image_generate_and_edit_meter_flat_rate_and_safety_id(monkeypatch):
    monkeypatch.setattr(settings, "META_AI_API_KEY", SecretStr("meta-media-key"))
    meter = AsyncMock()
    monkeypatch.setattr("services.ai_usage.run_metered_helper.record_ai_usage_durable", meter)
    deps = _deps()
    requests = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(
            200,
            json={
                "created": 1797465600,
                "data": [{"b64_json": base64.b64encode(_TINY_PNG).decode()}],
                "output_format": "png",
                "size": "1280x720",
            },
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as client:
        monkeypatch.setattr(meta_images, "retrying_http_client", lambda: client)
        generated = await meta_images.run_meta_image(
            deps=deps,
            prompt="A red fox in snow",
            route=_IMAGE_ROUTE,
            action="generate",
            aspect_ratio="16:9",
            input_media=(),
            output_format="png",
            usage_details={"media_model": "muse-image-2", "lab": "Meta"},
        )
        edited = await meta_images.run_meta_image(
            deps=deps,
            prompt="Combine @Image1 and @Image2",
            route=_IMAGE_ROUTE,
            action="edit",
            aspect_ratio=None,
            input_media=(
                BinaryContent(data=_TINY_PNG, media_type="image/png"),
                BinaryContent(data=_TINY_PNG, media_type="image/png"),
            ),
            output_format="png",
            usage_details={"media_model": "muse-image-2", "lab": "Meta"},
        )

    assert generated.data == _TINY_PNG
    assert edited.data == _TINY_PNG
    gen_req, edit_req = requests
    assert str(gen_req.url) == "https://api.meta.ai/v1/images/generations"
    assert gen_req.headers["Authorization"] == "Bearer meta-media-key"
    gen_body = json.loads(gen_req.content)
    assert gen_body["model"] == "muse-image-2.0"
    assert gen_body["size"] == "1280x720"
    assert gen_body["safety_identifier"] == safety_identifier(deps.user.id)

    assert str(edit_req.url) == "https://api.meta.ai/v1/images/edits"
    assert b"source_1.png" in edit_req.content and b"source_2.png" in edit_req.content

    events = [call.args[0] for call in meter.call_args_list]
    assert len(events) == 2
    assert all(
        event.provider == "meta"
        and event.model == "muse-image-2.0"
        and event.details["billed_usd"] == "0.01"
        for event in events
    )


async def test_meta_image_content_policy_refusal_retries_without_billing(monkeypatch):
    monkeypatch.setattr(settings, "META_AI_API_KEY", SecretStr("meta-media-key"))
    meter = AsyncMock()
    monkeypatch.setattr("services.ai_usage.run_metered_helper.record_ai_usage_durable", meter)

    def respond(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            400,
            json={
                "error": {
                    "code": "content_policy_violation",
                    "message": "Blocked by policy",
                }
            },
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as client:
        monkeypatch.setattr(meta_images, "retrying_http_client", lambda: client)
        with pytest.raises(ModelRetry, match="content policy"):
            await meta_images.run_meta_image(
                deps=_deps(),
                prompt="Blocked prompt",
                route=_IMAGE_ROUTE,
                action="generate",
                aspect_ratio="1:1",
                input_media=(),
                output_format="png",
                usage_details={"media_model": "muse-image-2", "lab": "Meta"},
            )

    event = meter.call_args.args[0]
    assert "billed_usd" not in event.details


async def test_meta_video_generate_polls_then_downloads_the_mp4(monkeypatch):
    monkeypatch.setattr(settings, "META_AI_API_KEY", SecretStr("meta-video-key"))
    monkeypatch.setattr(meta_video, "POLL_SECONDS", 0)
    seen = []
    polls = 0

    def respond(request: httpx2.Request) -> httpx2.Response:
        nonlocal polls
        seen.append((request.method, str(request.url), request.content))
        assert request.headers["Authorization"] == "Bearer meta-video-key"
        if request.url.path == "/v1/files":
            return httpx2.Response(200, json={"id": f"file-{len(seen)}"})
        if request.method == "POST" and request.url.path == "/v1/videos":
            assert request.headers["content-type"].startswith("application/json")
            return httpx2.Response(200, json={"id": "video_123", "status": "queued"})
        if request.method == "GET" and request.url.path == "/v1/videos/video_123":
            polls += 1
            if polls == 1:
                return httpx2.Response(200, json={"id": "video_123", "status": "in_progress"})
            return httpx2.Response(
                200, json={"id": "video_123", "status": "completed", "seconds": "10"}
            )
        if request.method == "GET" and request.url.path == "/v1/videos/video_123/content":
            return httpx2.Response(200, content=_TINY_MP4, headers={"content-type": "video/mp4"})
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    backend = MetaVideoBackend(transport=httpx2.MockTransport(respond))
    video_id = await backend.start(
        VideoGenerationRequest(
            provider_model="muse-video-2.0",
            prompt="The cat from @Image1 enters the scene from @Video1.",
            aspect_ratio="16:9",
            resolution="720p",
            duration_seconds=10,
            references=(
                VideoReference(kind="image", content=_TINY_PNG, media_type="image/png"),
                VideoReference(kind="video", content=_TINY_MP4, media_type="video/mp4"),
            ),
            safety_identifier="user-hash-123",
        )
    )
    assert video_id == "video_123"
    create_body = json.loads(seen[2][2])
    assert create_body == {
        "model": "muse-video-2.0",
        "prompt": "The cat from @Image1 enters the scene from @Video1.",
        "duration": 10,
        "ratio": "16:9",
        "resolution": "720p",
        "safety_identifier": "user-hash-123",
        "reference_images": [{"file_id": "file-1"}],
        "reference_videos": [{"file_id": "file-2"}],
    }

    clip = await backend.wait("muse-video-2.0", video_id, timeout_seconds=5, max_bytes=1024)
    assert clip.content == _TINY_MP4
    assert clip.media_type == "video/mp4"
    assert clip.billed_seconds == Decimal(10)


async def test_meta_video_edit_chains_video_id_and_falls_back_to_upload_on_404(monkeypatch):
    monkeypatch.setattr(settings, "META_AI_API_KEY", SecretStr("meta-video-key"))
    requests = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        requests.append((request.method, request.url.path, request.content))
        if request.url.path == "/v1/files":
            return httpx2.Response(200, json={"id": "file-uploaded"})
        body = json.loads(request.content)
        if body["reference_videos"] == [{"video_id": "video_expired"}]:
            return httpx2.Response(404, json={"error": {"message": "Not found"}})
        return httpx2.Response(200, json={"id": "video_edited", "status": "queued"})

    backend = MetaVideoBackend(transport=httpx2.MockTransport(respond))
    with pytest.raises(ChainExpiredError):
        await backend.start_edit(
            VideoEditRequest(
                provider_model="muse-video-2.0",
                instruction="Make @Video1 dusk.",
                safety_identifier="user-hash-123",
                previous_id="video_expired",
                aspect_ratio="9:16",
                duration_seconds=8,
            )
        )

    edited_id = await backend.start_edit(
        VideoEditRequest(
            provider_model="muse-video-2.0",
            instruction="Make @Video1 dusk.",
            safety_identifier="user-hash-123",
            video=_TINY_MP4,
            aspect_ratio="9:16",
            duration_seconds=8,
        )
    )
    assert edited_id == "video_edited"
    final_body = json.loads(requests[-1][2])
    assert final_body["reference_videos"] == [{"file_id": "file-uploaded"}]
    assert final_body["ratio"] == "9:16"
    assert final_body["duration"] == 8


async def test_meta_video_refusal_and_lost_contact_errors(monkeypatch):
    monkeypatch.setattr(settings, "META_AI_API_KEY", SecretStr("meta-video-key"))
    monkeypatch.setattr(meta_video, "POLL_SECONDS", 0)

    def failed_policy(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json={
                "id": "video_bad",
                "status": "failed",
                "error": {
                    "code": "content_policy_violation",
                    "message": "Blocked",
                    "retryable": False,
                },
            },
        )

    with pytest.raises(VideoGenerationError) as caught:
        await MetaVideoBackend(transport=httpx2.MockTransport(failed_policy)).wait(
            "muse-video-2.0", "video_bad", timeout_seconds=5, max_bytes=1024
        )
    assert caught.value.refused is True
    assert caught.value.still_running is False

    def unreachable(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("down", request=request)

    with pytest.raises(VideoGenerationError) as lost:
        await MetaVideoBackend(transport=httpx2.MockTransport(unreachable)).wait(
            "muse-video-2.0", "video_running", timeout_seconds=5, max_bytes=1024
        )
    assert lost.value.still_running is True


async def test_meta_video_fetch_gives_up_only_on_a_finished_job(monkeypatch):
    """The sweep settles what fetch raises, so an unreadable job must stay open."""
    monkeypatch.setattr(settings, "META_AI_API_KEY", SecretStr("meta-video-key"))
    job: dict = {"status": "in_progress"}
    status_code, content = 200, httpx2.Response(503)

    def respond(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/content"):
            return content
        return httpx2.Response(status_code, json={"id": "video_1", "seconds": "6", **job})

    backend = MetaVideoBackend(transport=httpx2.MockTransport(respond))

    async def fetch():
        return await backend.fetch("muse-video-2.0", "video_1", max_bytes=1024)

    assert await fetch() is None
    status_code = 503
    assert await fetch() is None
    status_code = 200
    job = {"status": "completed"}
    assert await fetch() is None

    content = httpx2.Response(200, content=_TINY_MP4)
    clip = await fetch()
    assert clip is not None and clip.content == _TINY_MP4

    content = httpx2.Response(200, content=b"x" * 2048)
    with pytest.raises(VideoGenerationError) as too_large:
        await fetch()
    # Meta still charged for the clip that can't be saved.
    assert too_large.value.billed_seconds == Decimal(6)
    job = {"status": "failed", "error": {"code": "server_error", "message": "Broken"}}
    with pytest.raises(VideoGenerationError):
        await fetch()


async def test_a_finished_clip_that_cant_be_downloaded_stays_open_for_the_sweep(monkeypatch):
    monkeypatch.setattr(settings, "META_AI_API_KEY", SecretStr("meta-video-key"))

    def respond(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/content"):
            return httpx2.Response(502)
        return httpx2.Response(200, json={"id": "video_1", "status": "completed", "seconds": "6"})

    with pytest.raises(VideoGenerationError) as caught:
        await MetaVideoBackend(transport=httpx2.MockTransport(respond)).wait(
            "muse-video-2.0", "video_1", timeout_seconds=5, max_bytes=1024
        )
    assert caught.value.still_running is True


@pytest.mark.parametrize("failed", [False, True])
async def test_a_meta_clip_is_metered_at_the_catalogue_price_with_its_input(monkeypatch, failed):
    meter = AsyncMock()
    monkeypatch.setattr(generation, "record_ai_usage_durable", meter)
    record = MediaGeneration(
        id=uuid4(),
        task="edit_video",
        media_model="muse-video-2",
        route="meta",
        provider_model="muse-video-2.0",
        request={"prompt_digest": "sha256:0", "input_video_seconds": "5.5"},
    )
    result = (
        VideoGenerationError("The clip is too large to save.", billed_seconds=Decimal(6))
        if failed
        else GeneratedVideo(_TINY_MP4, "video/mp4", 0, 0, None, billed_seconds=Decimal(6))
    )

    await generation.meter_clip(
        AgentRun(id=uuid4(), workspace_id=uuid4(), agent_id=uuid4(), conversation_id=uuid4()),
        record,
        result,
    )

    event = meter.call_args.args[0]
    # $0.08 a second for 6 seconds out and 5.5 in.
    assert Decimal(event.details["billed_usd"]) == Decimal("0.92")
    assert event.unmeasured_requests == 0
