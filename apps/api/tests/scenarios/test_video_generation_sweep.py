# apps/api/tests/scenarios/test_video_generation_sweep.py

"""The sweep that settles a paid video call its run left open: a finished clip is saved and
metered once, anything else fails, and a live run's call is left to the run."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from core.database import set_session_tenant_context
from core.settings import settings
from models.agent_run import AgentRun
from models.ai_usage_event import AIUsageEvent
from models.files import File, FileRevision
from models.jobs import Job
from models.media_generation import MediaGeneration
from services.agent_runs.build_family_recovery_evidence import build_family_recovery_evidence
from services.agents.runtime.tools.video.generation import meter_clip
from services.agents.runtime.tools.video.settle_open_generations import NOT_SENT
from services.jobs.handlers.sweep_open_media_generations import (
    SETTLE_MEDIA_GENERATION_KIND,
    SWEEP_OPEN_MEDIA_GENERATIONS_KIND,
    settle_media_generation_job,
    sweep_open_media_generations,
)
from tests.support.scenario import build_scenario_agent
from tests.support.storage import reset_storage_provider_cache
from tests.support.video_generation import FakeVideoBackend, use_fake_video_backend

REQUEST = {
    "prompt_digest": "sha256:" + "0" * 64,
    "name": "steam-rising.mp4",
    "aspect_ratio": "9:16",
    "resolution": "720p",
    "duration_seconds": 8,
    "estimated_cost_usd": "0.56",
}


@pytest.fixture
def backend(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "STORAGE_PROVIDER", "local_fs")
    monkeypatch.setattr(settings, "LOCAL_STORAGE_ROOT", str(tmp_path))
    reset_storage_provider_cache()
    yield use_fake_video_backend(monkeypatch)
    reset_storage_provider_cache()


async def _open_calls(db_session_factory, context, *calls: tuple[str, str | None]) -> None:
    """Records calls a stopped worker left open an hour ago: (tool call ID, Google's ID)."""
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        for call_id, external_id in calls:
            db.add(
                MediaGeneration(
                    workspace_id=context.workspace_id,
                    run_id=context.run_id,
                    tool_call_id=call_id,
                    task="text_to_video",
                    media_model="omni-1.2-flash",
                    route="google",
                    provider_model="gemini-omni-1.2-flash",
                    external_id=external_id,
                    status="running" if external_id else "requested",
                    request=REQUEST,
                    updated_at=datetime.now(UTC) - timedelta(hours=1),
                )
            )
        await db.commit()


async def _set_run_status(db_session_factory, context, status: str) -> None:
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        await db.execute(
            update(AgentRun).where(AgentRun.id == context.run_id).values(status=status)
        )
        await db.commit()


async def _sweep(db_session_factory, context) -> None:
    """Runs the sweep's two jobs: find and queue as maintenance, then settle in the workspace."""
    async with db_session_factory() as db:
        await sweep_open_media_generations(
            db, Job(id=uuid4(), kind=SWEEP_OPEN_MEDIA_GENERATIONS_KIND)
        )
        queued = (
            await db.scalars(select(Job).where(Job.kind == SETTLE_MEDIA_GENERATION_KIND))
        ).all()
        await db.commit()
    for job in queued:
        async with db_session_factory() as db:
            await set_session_tenant_context(
                db, workspace_id=job.workspace_id, user_id=context.user_id
            )
            await settle_media_generation_job(db, job)


async def test_a_finished_clip_is_saved_as_the_call_would_have_and_metered_once(
    db_session_factory, backend: FakeVideoBackend
) -> None:
    context = await build_scenario_agent(db_session_factory)
    await _open_calls(db_session_factory, context, ("generate", "interaction-1"))
    await _set_run_status(db_session_factory, context, "failed")
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        run = await db.get_one(AgentRun, context.run_id)
        [record] = (await db.scalars(select(MediaGeneration))).all()
        # The tool metered the clip, then the worker stopped before saving it.
        await meter_clip(run, record, await backend.fetch("", "interaction-1", max_bytes=1024))

    await _sweep(db_session_factory, context)
    await _sweep(db_session_factory, context)

    assert backend.fetches == ["interaction-1", "interaction-1"]
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        [file] = (await db.scalars(select(File).where(File.category == "video"))).all()
        assert file.name == "steam-rising.mp4"
        revision = await db.get_one(FileRevision, file.current_revision_id)
        assert (revision.generation["external_id"], revision.generation["duration_seconds"]) == (
            "interaction-1",
            8,
        )
        [record] = (await db.scalars(select(MediaGeneration))).all()
        assert (record.status, record.revision_id) == ("saved", revision.id)
        [usage] = (
            await db.scalars(select(AIUsageEvent).where(AIUsageEvent.purpose == "video_generation"))
        ).all()
        assert (usage.id, usage.output_tokens) == (record.id, 24_293)


async def test_calls_that_cant_be_recovered_fail_and_a_live_runs_call_is_left_alone(
    db_session_factory, backend: FakeVideoBackend
) -> None:
    backend.refuse = True
    context = await build_scenario_agent(db_session_factory)
    await _open_calls(
        db_session_factory, context, ("generate-sent", "interaction-1"), ("generate-unsent", None)
    )

    # A running run may still be waiting on its clip, so the sweep doesn't touch it.
    await _set_run_status(db_session_factory, context, "running")
    await _sweep(db_session_factory, context)
    assert backend.fetches == []

    await _set_run_status(db_session_factory, context, "failed")
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        run = await db.get_one(AgentRun, context.run_id)
        evidence = await build_family_recovery_evidence(db, family=[run])
    # The run's recovery lists both, with the estimate the approver saw.
    assert {
        (action["tool_call_id"], action["status"], action.get("possible_charge_usd"))
        for action in evidence["recovery"]["actions"]
    } == {("generate-sent", "uncertain", "0.56"), ("generate-unsent", "uncertain", "0.56")}

    await _sweep(db_session_factory, context)

    assert backend.fetches == ["interaction-1"]
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        records = {
            record.tool_call_id: record for record in await db.scalars(select(MediaGeneration))
        }
        assert records["generate-sent"].status == "failed"
        assert (records["generate-unsent"].status, records["generate-unsent"].error) == (
            "failed",
            NOT_SENT,
        )
        assert (await db.scalars(select(File).where(File.category == "video"))).all() == []
        # Google may bill a clip it failed, so the sent call is metered without tokens.
        [usage] = (
            await db.scalars(select(AIUsageEvent).where(AIUsageEvent.purpose == "video_generation"))
        ).all()
        assert usage.details["unmeasured_requests"] == 1
