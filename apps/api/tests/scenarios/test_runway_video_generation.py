# apps/api/tests/scenarios/test_runway_video_generation.py

"""generate_video through Runway: one task per call, saved and metered by Runway's charge."""

import json
from collections.abc import Callable

import httpx2 as httpx
import pytest
from sqlalchemy import select

from core.database import set_session_tenant_context
from core.settings import settings
from models.ai_usage_event import AIUsageEvent
from models.files import File, FileRevision
from models.media_generation import MediaGeneration
from services.agents.runtime.entity_references.domain import FileReference
from tests.support.media import persist_image
from tests.support.runway import TASK_ID, mock_runway, request_body, task
from tests.support.scenario import (
    ToolCall,
    ToolTurn,
    build_scenario_agent,
    run_scenario,
    scripted_model,
)
from tests.support.storage import reset_storage_provider_cache
from tests.support.video_generation import CLIP

CLIP_URL = "https://dnznrvs05pmza.cloudfront.net/output/clip.mp4?_jwt=signed"


@pytest.fixture(autouse=True)
def runway_only(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "GOOGLE_VERTEX_AI", False)
    monkeypatch.setattr(settings, "GOOGLE_API_KEY", None)
    monkeypatch.setattr(settings, "STORAGE_PROVIDER", "local_fs")
    monkeypatch.setattr(settings, "LOCAL_STORAGE_ROOT", str(tmp_path))
    reset_storage_provider_cache()
    yield
    reset_storage_provider_cache()


def _runway(*polls: httpx.Response) -> Callable[[httpx.Request], httpx.Response]:
    """Accept one video task, answer its polls in order, and serve the clip."""
    answers = list(polls)

    def respond(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/v1/text_to_video":
            return httpx.Response(200, json={"id": TASK_ID})
        if request.url.path == f"/v1/tasks/{TASK_ID}":
            return answers.pop(0)
        if request.url.host == "dnznrvs05pmza.cloudfront.net":
            return httpx.Response(200, content=CLIP, headers={"content-type": "video/mp4"})
        return httpx.Response(404, json={"error": "Not found"})

    return respond


async def _context(db_session_factory):
    return await build_scenario_agent(
        db_session_factory,
        tool_names=["generate_video"],
        tool_policies={"generate_video": "auto"},
    )


async def _run(db_session_factory, monkeypatch, context, handler, **arguments):
    call = ToolCall("generate_video", {"prompt": "A bottle on marble", **arguments}, "runway")
    async with mock_runway(monkeypatch, handler) as requests:
        result = await run_scenario(
            db_session_factory,
            context,
            model=scripted_model(turns=[ToolTurn((call,)), "Done."]),
        )
    return result, requests


async def _usage_and_record(db_session_factory, context) -> tuple[AIUsageEvent, MediaGeneration]:
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        [usage] = (
            await db.scalars(select(AIUsageEvent).where(AIUsageEvent.purpose == "video_generation"))
        ).all()
        [record] = (await db.scalars(select(MediaGeneration))).all()
        return usage, record


async def test_a_runway_clip_is_saved_with_its_task_id_and_metered_by_runways_charge(
    db_session_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    context = await _context(db_session_factory)
    bottle = await persist_image(
        db_session_factory,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        name="bottle.png",
    )
    handler = _runway(
        httpx.Response(200, json=task("RUNNING")),
        # A failed read is ridden out rather than losing the paid clip.
        httpx.Response(502, json={"error": "Bad gateway"}),
        httpx.Response(200, json=task("SUCCEEDED", output=[CLIP_URL], cost={"credits": 126})),
    )

    result, requests = await _run(
        db_session_factory,
        monkeypatch,
        context,
        handler,
        duration_seconds=8,
        image_file_ids=[
            FileReference(entity_id=bottle.id, label=bottle.name).model_dump(mode="json")
        ],
    )

    assert result.run.status == "completed"
    # Kling 4 is the first Runway model, so it serves a Runway-only deployment by default.
    body = request_body(requests[0])
    assert (body["model"], body["ratio"], body["duration"]) == ("kling_4", "720:1280", 8)
    assert body["references"] == [{"uri": "data:image/png;base64,Ym90dGxlLnBuZw=="}]
    [returned] = result.tool_returns("generate_video")
    assert returned["content"]["cost_usd"] == "1.26"
    usage, record = await _usage_and_record(db_session_factory, context)
    assert (usage.provider, usage.details["billed_usd"]) == ("runway", "1.26")
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        revision = await db.get_one(FileRevision, record.revision_id)
        assert revision.generation["external_id"] == TASK_ID
        file = await db.get_one(File, revision.file_id)
        assert file.category == "video"


async def test_a_refused_runway_clip_saves_nothing_and_meters_the_charge_runway_reports(
    db_session_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused = task("FAILED", failureCode="SAFETY.INPUT.TEXT", cost={"credits": 80})
    handler = _runway(httpx.Response(200, json=refused))

    context = await _context(db_session_factory)
    result, _requests = await _run(
        db_session_factory, monkeypatch, context, handler, model="seedance-2.5"
    )

    assert result.run.status == "completed"
    assert result.tool_returns("generate_video") == []
    assert "content policy" in json.dumps([message.parts for message in result.messages])
    usage, record = await _usage_and_record(db_session_factory, context)
    assert record.status == "failed"
    # Runway reported the charge, so the call is priced rather than unmeasured.
    assert usage.details["billed_usd"] == "0.80"
    assert usage.details.get("unmeasured_requests", 0) == 0


async def test_a_clip_runway_stops_answering_for_stays_open_for_the_sweep(
    db_session_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    handler = _runway(*[httpx.Response(502, json={"error": "Bad gateway"})] * 5)

    context = await _context(db_session_factory)
    result, requests = await _run(db_session_factory, monkeypatch, context, handler)

    [returned] = result.tool_returns("generate_video")
    assert returned["outcome"] == "failed"
    # The task is still running and charged, so it's neither cancelled nor written off.
    assert "DELETE" not in [request.method for request in requests]
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        [record] = (await db.scalars(select(MediaGeneration))).all()
        assert (record.status, record.external_id) == ("running", TASK_ID)
        metered = select(AIUsageEvent.id).where(AIUsageEvent.purpose == "video_generation")
        assert (await db.scalars(metered)).all() == []


async def test_a_prompt_too_long_for_gen_4_5_is_refused_free_and_the_agent_shortens_it(
    db_session_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    context = await _context(db_session_factory)
    settings_ = {"model": "gen-4.5", "duration_seconds": 5}
    long_call = ToolCall("generate_video", {"prompt": "A bottle. " * 150, **settings_}, "long")
    short_call = ToolCall("generate_video", {"prompt": "A bottle on marble", **settings_}, "short")
    handler = _runway(
        httpx.Response(200, json=task("SUCCEEDED", output=[CLIP_URL], cost={"credits": 60}))
    )

    async with mock_runway(monkeypatch, handler) as requests:
        result = await run_scenario(
            db_session_factory,
            context,
            model=scripted_model(turns=[ToolTurn((long_call,)), ToolTurn((short_call,)), "Done."]),
        )

    assert result.run.status == "completed"
    assert "Shorten it" in json.dumps([message.parts for message in result.messages])
    # Only the shortened prompt reached Runway, and only it has a paid record.
    [submit] = [request for request in requests if request.method == "POST"]
    assert request_body(submit)["promptText"] == "A bottle on marble"
    [returned] = result.tool_returns("generate_video")
    assert returned["content"]["cost_usd"] == "0.60"
    _usage, record = await _usage_and_record(db_session_factory, context)
    assert (record.tool_call_id, record.status) == ("short", "saved")
