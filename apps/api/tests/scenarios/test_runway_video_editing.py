# apps/api/tests/scenarios/test_runway_video_editing.py

"""edit_video through Runway: Aleph 2.0 uploads the clip, follows guide images, and is metered
by Runway's charge."""

import httpx2 as httpx
import pytest
from sqlalchemy import select

from core.database import set_session_tenant_context
from core.settings import settings
from models.ai_usage_event import AIUsageEvent
from models.files import File, FileRevision
from models.media_generation import MediaGeneration
from services.agents.runtime.entity_references.domain import FileReference
from services.media.runway import INSUFFICIENT_CREDITS
from tests.support.media import file_tool_turn, persist_analysed_video, persist_image
from tests.support.runway import TASK_ID, mock_runway, request_body, task
from tests.support.scenario import build_scenario_agent, run_scenario, scripted_model
from tests.support.storage import reset_storage_provider_cache
from tests.support.video_generation import CLIP

CLIP_URL = "https://dnznrvs05pmza.cloudfront.net/output/clip.mp4?_jwt=signed"
INSTRUCTION = "Swap the cup for the bottle in the guide image. Keep the hand and camera move."


@pytest.fixture(autouse=True)
def runway_only(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "GOOGLE_VERTEX_AI", False)
    monkeypatch.setattr(settings, "GOOGLE_API_KEY", None)
    monkeypatch.setattr(settings, "STORAGE_PROVIDER", "local_fs")
    monkeypatch.setattr(settings, "LOCAL_STORAGE_ROOT", str(tmp_path))
    reset_storage_provider_cache()
    yield
    reset_storage_provider_cache()


def _runway(request: httpx.Request) -> httpx.Response:
    """Accept one edit task, report it finished at 140 credits, and serve the clip."""
    if request.method == "POST" and request.url.path == "/v1/video_to_video":
        return httpx.Response(200, json={"id": TASK_ID})
    if request.url.path == f"/v1/tasks/{TASK_ID}":
        return httpx.Response(200, json=task("SUCCEEDED", output=[CLIP_URL], cost={"credits": 140}))
    if request.url.host == "dnznrvs05pmza.cloudfront.net":
        return httpx.Response(200, content=CLIP, headers={"content-type": "video/mp4"})
    return httpx.Response(404, json={"error": "Not found"})


async def _cup(db_session_factory, context, *, generation: dict | None = None, fps: float = 30.0):
    file = await persist_analysed_video(
        db_session_factory,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        name="cup.mp4",
        duration_ms=5_000,
        speech=None,
        fps=fps,
    )
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        revision = await db.get_one(FileRevision, file.current_revision_id)
        revision.generation = generation
        await db.commit()
        return file, revision.id


async def _edit(
    db_session_factory, monkeypatch, context, file: File, base, handler=_runway, **arguments
):
    turn = file_tool_turn(
        "edit_video",
        file,
        instruction=INSTRUCTION,
        base_revision_id=str(base),
        model="aleph-2.0",
        **arguments,
    )
    async with mock_runway(monkeypatch, handler) as requests:
        result = await run_scenario(
            db_session_factory, context, model=scripted_model(turns=[turn, "Done."])
        )
    return result, requests


async def test_an_aleph_edit_uploads_a_runway_clip_with_its_guide_image_and_saves_it_metered(
    db_session_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    context = await build_scenario_agent(
        db_session_factory, tool_names=["edit_video"], tool_policies={"edit_video": "auto"}
    )
    # Made by Runway, which keeps nothing to chain from, so the clip is uploaded.
    made_by_runway = {
        "route": "runway",
        "media_model": "kling-4",
        "provider_model": "kling_4",
        "external_id": "earlier-task",
        "task": "text_to_video",
        "prompt_digest": "sha256:" + "0" * 64,
    }
    file, base = await _cup(db_session_factory, context, generation=made_by_runway)
    bottle = await persist_image(
        db_session_factory,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        name="bottle.png",
    )
    guide = FileReference(entity_id=bottle.id, label=bottle.name).model_dump(mode="json")

    result, requests = await _edit(
        db_session_factory, monkeypatch, context, file, base, image_file_ids=[guide]
    )

    assert result.run.status == "completed"
    [submit] = [request for request in requests if request.method == "POST"]
    body = request_body(submit)
    assert (body["model"], body["promptText"]) == ("aleph2", INSTRUCTION)
    assert body["videoUri"].startswith("data:video/mp4;base64,")
    # One guide image applies from the start.
    assert body["keyframes"] == [{"uri": "data:image/png;base64,Ym90dGxlLnBuZw==", "seconds": 0.0}]
    [returned] = result.tool_returns("edit_video")
    assert (returned["content"]["revision_number"], returned["content"]["cost_usd"]) == (2, "1.40")
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        [record] = (await db.scalars(select(MediaGeneration))).all()
        revision = await db.get_one(FileRevision, record.revision_id)
        assert revision.generation["external_id"] == TASK_ID
        assert revision.generation["reference_revision_ids"] == [str(bottle.current_revision_id)]
        [usage] = (
            await db.scalars(select(AIUsageEvent).where(AIUsageEvent.purpose == "video_generation"))
        ).all()
        assert (usage.provider, usage.details["billed_usd"]) == ("runway", "1.40")


async def test_a_clip_over_alephs_frame_rate_is_refused_before_any_paid_call(
    db_session_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    context = await build_scenario_agent(
        db_session_factory, tool_names=["edit_video"], tool_policies={"edit_video": "auto"}
    )
    file, base = await _cup(db_session_factory, context, fps=60.0)

    result, requests = await _edit(db_session_factory, monkeypatch, context, file, base)

    assert result.run.status == "completed"
    assert requests == []
    assert "up to 30 frames a second" in str([message.parts for message in result.messages])
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        assert (await db.scalars(select(MediaGeneration))).all() == []


async def test_an_edit_runways_balance_cant_cover_tells_the_agent_to_ask_for_credits(
    db_session_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    context = await build_scenario_agent(
        db_session_factory, tool_names=["edit_video"], tool_policies={"edit_video": "auto"}
    )
    file, base = await _cup(db_session_factory, context)

    def short_of_credits(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400, json={"error": "You do not have enough credits to run this task."}
        )

    result, requests = await _edit(
        db_session_factory, monkeypatch, context, file, base, handler=short_of_credits
    )

    assert result.run.status == "completed"
    assert [request.method for request in requests] == ["POST"]
    assert INSUFFICIENT_CREDITS in str([message.parts for message in result.messages])
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        [record] = (await db.scalars(select(MediaGeneration))).all()
        assert (record.status, record.error) == ("failed", INSUFFICIENT_CREDITS)
        # Runway ran nothing, so nothing is metered.
        usage = select(AIUsageEvent).where(AIUsageEvent.purpose == "video_generation")
        assert (await db.scalars(usage)).all() == []
