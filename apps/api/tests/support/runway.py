# apps/api/tests/support/runway.py

"""A recorded Runway API for tests: one task that runs once, then succeeds."""

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial

import httpx2 as httpx
import pytest
from pydantic import SecretStr

from core.settings import settings
from services.agents.runtime.tools.native import runway_images
from services.media import runway, runway_video
from tests.support.openai_images import IMAGE_BYTES

TASK_ID = "4c6f2d1e-8a1b-4c2d-9e3f-0a1b2c3d4e5f"
OUTPUT_URL = "https://dnznrvs05pmza.cloudfront.net/output/image.png?_jwt=signed"


def task(status: str, **fields) -> dict:
    return {"id": TASK_ID, "status": status, "createdAt": "2026-11-30T00:00:00Z", **fields}


def recorded_runway(request: httpx.Request, *, polls: list[int]) -> httpx.Response:
    """Answer like Runway: accept the task, report it running once, then succeeded."""
    if request.method == "POST" and request.url.path == "/v1/text_to_image":
        return httpx.Response(200, json={"id": TASK_ID, "estimatedCost": {"credits": 2}})
    if request.url.path == f"/v1/tasks/{TASK_ID}":
        polls.append(1)
        if len(polls) == 1:
            return httpx.Response(200, json=task("RUNNING", progress=0.5))
        return httpx.Response(200, json=task("SUCCEEDED", output=[OUTPUT_URL], cost={"credits": 2}))
    if request.url.host == "dnznrvs05pmza.cloudfront.net":
        return httpx.Response(200, content=IMAGE_BYTES, headers={"content-type": "image/png"})
    return httpx.Response(404, json={"error": "Not found"})


def request_body(request: httpx.Request) -> dict:
    return json.loads(request.content)


@asynccontextmanager
async def mock_runway(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx.Request], httpx.Response] | None = None,
) -> AsyncIterator[list[httpx.Request]]:
    """Route Runway calls to ``handler`` with the key set and polling instant."""
    requests: list[httpx.Request] = []
    polls: list[int] = []
    respond = handler or partial(recorded_runway, polls=polls)

    def record(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return respond(request)

    monkeypatch.setattr(settings, "RUNWAY_API_KEY", SecretStr("key_runway-test"))
    monkeypatch.setattr(runway, "POLL_SECONDS", 0.0)
    client = partial(runway.RunwayClient, transport=httpx.MockTransport(record))
    monkeypatch.setattr(runway_images, "RunwayClient", client)
    monkeypatch.setattr(runway_video, "RunwayClient", client)
    yield requests
