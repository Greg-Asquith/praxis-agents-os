# apps/api/tests/services/media/test_runway.py

"""Runway tasks: what is sent, how refusals and charges are metered, and what is fetched."""

import base64
import struct
from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import httpx2 as httpx
import pytest
from pydantic import SecretStr
from pydantic_ai import ModelRetry, ToolFailed
from pydantic_ai.messages import BinaryContent

from core.settings import settings
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.native import image_generation
from services.media import runway
from services.media.generation import VideoEditRequest, VideoGenerationRequest, VideoReference
from services.media.runway_video import RunwayVideoBackend
from tests.support.openai_images import IMAGE_BYTES
from tests.support.runway import OUTPUT_URL, TASK_ID, mock_runway, request_body, task

# A PNG header for a 1600 x 900 image; Runway only reads it as a reference.
_LANDSCAPE_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">II", 1600, 900) + b"\x08"


@pytest.fixture(autouse=True)
def runway_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "RUNWAY_API_KEY", SecretStr("key_runway-test"))


@pytest.fixture
def usage_events(monkeypatch: pytest.MonkeyPatch) -> list:
    events = []

    async def record(event) -> bool:
        events.append(event)
        return True

    monkeypatch.setattr("services.ai_usage.run_metered_helper.record_ai_usage_durable", record)
    return events


def _deps() -> RuntimeDeps:
    ids = {name: SimpleNamespace(id=uuid4()) for name in ("workspace", "agent", "user", "run")}
    return cast(RuntimeDeps, SimpleNamespace(**ids, conversation=SimpleNamespace(id=uuid4())))


async def _run(model: str, *, action: str = "generate", sources=(), aspect_ratio=None):
    task_name = "edit_image" if action == "edit" else "text_to_image"
    choice = image_generation.resolve_image_model(model, task_name)
    return await image_generation.run_native_image_generation(
        deps=_deps(),
        prompt="A red bottle on marble",
        aspect_ratio=aspect_ratio,
        model_spec=choice.spec,
        action=action,
        input_media=sources,
        usage_details=choice.usage_details,
        route=choice.route,
    )


async def test_an_edit_sends_references_in_the_source_shape_and_meters_runways_charge(
    monkeypatch: pytest.MonkeyPatch, usage_events: list
) -> None:
    async with mock_runway(monkeypatch) as requests:
        image = await _run(
            "ideogram-4.5",
            action="edit",
            sources=(BinaryContent(data=_LANDSCAPE_PNG, media_type="image/png"),),
        )

    submit, first_poll, second_poll, download = requests
    body = request_body(submit)
    assert submit.headers["X-Runway-Version"] == runway.RUNWAY_API_VERSION
    assert body["model"] == "ideogram_4_5"
    assert body["quality"] == "medium"
    # 1600 x 900 is closest to 16:9.
    assert body["ratio"] == "1280:720"
    [reference] = body["referenceImages"]
    assert reference["uri"] == f"data:image/png;base64,{base64.b64encode(_LANDSCAPE_PNG).decode()}"
    assert first_poll.url.path == second_poll.url.path == f"/v1/tasks/{TASK_ID}"
    assert str(download.url) == OUTPUT_URL
    assert "authorization" not in download.headers
    assert image.data == IMAGE_BYTES
    assert image.vendor_metadata == {"provider_task_id": TASK_ID}
    [event] = usage_events
    assert (event.provider, event.model, event.requests) == ("runway", "ideogram_4_5", 1)
    assert event.details["provider_task_id"] == TASK_ID
    assert event.details["billed_usd"] == "0.02"
    assert event.details["media_model"] == "ideogram-4.5"


async def test_a_moderation_refusal_saves_nothing_and_meters_the_charge(
    monkeypatch: pytest.MonkeyPatch, usage_events: list
) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"id": TASK_ID})
        return httpx.Response(
            200,
            json=task(
                "FAILED",
                failure="private moderation detail",
                failureCode="SAFETY.INPUT.TEXT",
                cost={"credits": 2},
            ),
        )

    async with mock_runway(monkeypatch, refuse) as requests:
        with pytest.raises(ModelRetry, match="content policy") as caught:
            await _run("seedream-5.5")

    assert "private" not in str(caught.value)
    assert [request.method for request in requests] == ["POST", "GET"]
    [event] = usage_events
    assert event.details["billed_usd"] == "0.02"


@pytest.mark.parametrize(
    "output_url",
    [
        "https://attacker.example/image.png",
        "http://dnznrvs05pmza.cloudfront.net/image.png",
    ],
    ids=["other host", "plain http"],
)
async def test_an_output_off_runways_documented_host_is_never_fetched(
    monkeypatch: pytest.MonkeyPatch, usage_events: list, output_url: str
) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"id": TASK_ID})
        return httpx.Response(200, json=task("SUCCEEDED", output=[output_url]))

    async with mock_runway(monkeypatch, respond) as requests:
        with pytest.raises(ToolFailed, match="unexpected address"):
            await _run("gen-4-image", aspect_ratio="9:16")

    assert [request.url.host for request in requests] == ["api.dev.runwayml.com"] * 2
    assert request_body(requests[0])["ratio"] == "720:1280"


async def test_an_output_past_the_size_cap_is_refused_while_streaming() -> None:
    async def chunks():
        yield b"x" * 600
        yield b"x" * 600

    def respond(request: httpx.Request) -> httpx.Response:
        # A streamed body has no Content-Length, so only the running count can stop it.
        return httpx.Response(200, content=chunks())

    async with runway.RunwayClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(runway.RunwayError, match="larger than Files accepts"):
            await client.download(OUTPUT_URL, max_bytes=1000)


async def test_a_paid_request_that_times_out_after_connecting_isnt_called_unsent() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("no answer", request=request)

    async with runway.RunwayClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(runway.RunwayError, match="may have been accepted"):
            await client.submit("/v1/text_to_video", {"model": "kling_4"})


async def test_a_task_past_its_deadline_is_cancelled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runway, "POLL_SECONDS", 10.0)
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=task("RUNNING"))

    async with runway.RunwayClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(runway.RunwayError, match="cancelled"):
            await client.wait(TASK_ID, timeout_seconds=5)

    assert [request.method for request in requests] == ["GET", "DELETE"]


@pytest.mark.parametrize(
    ("model", "resolution", "ratio"),
    [("gen4.5", "720p", "1280:720"), ("kling_4_5", "1080p", "auto_1080p")],
)
async def test_first_frame_models_send_their_image_as_the_opening_frame(
    monkeypatch: pytest.MonkeyPatch, model: str, resolution: str, ratio: str
) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": TASK_ID})

    async with mock_runway(monkeypatch, respond) as requests:
        await RunwayVideoBackend().start(
            VideoGenerationRequest(
                provider_model=model,
                prompt="Push in on the bottle",
                aspect_ratio="16:9",
                resolution=resolution,
                duration_seconds=5,
                safety_identifier="user-hash",
                references=(VideoReference("image", b"bottle", "image/png"),),
            )
        )

    [request] = requests
    assert request.url.path == "/v1/image_to_video"
    body = request_body(request)
    assert body["promptImage"] == [{"uri": "data:image/png;base64,Ym90dGxl", "position": "first"}]
    assert body["ratio"] == ratio


async def test_kling_and_seedance_edits_send_the_clip_in_each_models_own_shape(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": TASK_ID})

    async with mock_runway(monkeypatch, respond) as requests:
        for model in ("kling_4", "seedance2_5", "seedance2_6"):
            await RunwayVideoBackend().start_edit(
                VideoEditRequest(
                    model,
                    "Make it dusk",
                    safety_identifier="user-hash",
                    video=b"clip",
                    resolution="1080p",
                )
            )

    kling, *seedance = (request_body(request) for request in requests)
    assert {request.url.path for request in requests} == {"/v1/video_to_video"}
    # Kling keeps the source's shape; Seedance edits in place only in its edit mode.
    assert kling == {
        "model": "kling_4",
        "videoUri": "data:video/mp4;base64,Y2xpcA==",
        "promptText": "Make it dusk",
        "ratio": "auto_1080p",
    }
    assert seedance == [
        {
            "model": model,
            "promptVideo": "data:video/mp4;base64,Y2xpcA==",
            "promptText": "Make it dusk",
            "mode": "edit",
            "duration": "auto",
        }
        for model in ("seedance2_5", "seedance2_6")
    ]
