# apps/api/tests/scenarios/test_video_editing.py

"""edit_video: one paid edit per tool call, saved as the File's next revision."""

from types import SimpleNamespace
from uuid import UUID

import pytest
from pydantic import SecretStr
from sqlalchemy import select

from core.database import set_session_tenant_context
from core.settings import settings
from models.files import File, FileRevision
from models.media_generation import MediaGeneration
from models.workspace import Workspace
from services.agents.runtime.entity_references.domain import FileReference
from services.agents.runtime.tools.video import edit_video
from services.files.append_file_revision import append_file_revision
from services.files.revision_actor import FileRevisionActor
from tests.support.media import file_tool_turn, persist_analysed_video, persist_image
from tests.support.scenario import build_scenario_agent, run_scenario, scripted_model
from tests.support.storage import reset_storage_provider_cache
from tests.support.video_generation import CLIP, FakeVideoBackend, use_fake_video_backend

INSTRUCTION = "Make it dusk. Keep the cup and the camera move the same."
GENERATION = {
    "route": "google",
    "media_model": "omni-1.2-flash",
    "provider_model": "gemini-omni-1.2-flash",
    "external_id": "interaction-1",
    "task": "text_to_video",
    "prompt_digest": "sha256:" + "0" * 64,
}


@pytest.fixture
def backend(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "STORAGE_PROVIDER", "local_fs")
    monkeypatch.setattr(settings, "LOCAL_STORAGE_ROOT", str(tmp_path))
    reset_storage_provider_cache()
    yield use_fake_video_backend(monkeypatch)
    reset_storage_provider_cache()


async def _context(db_session_factory):
    return await build_scenario_agent(
        db_session_factory, tool_names=["edit_video"], tool_policies={"edit_video": "auto"}
    )


async def _video(
    db_session_factory, context, *, duration_ms: int, generation: dict | None = None
) -> tuple[File, UUID]:
    file = await persist_analysed_video(
        db_session_factory,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        name="cup.mp4",
        duration_ms=duration_ms,
        speech=None,
    )
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        revision = await db.get_one(FileRevision, file.current_revision_id)
        revision.generation = generation
        await db.commit()
        return file, revision.id


def _edit(file: File, base_revision_id: UUID, call_id: str = "edit"):
    return file_tool_turn(
        "edit_video",
        file,
        call_id,
        instruction=INSTRUCTION,
        base_revision_id=str(base_revision_id),
    )


async def _revisions(db_session_factory, context, file: File) -> list[FileRevision]:
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        return list(
            (
                await db.scalars(
                    select(FileRevision)
                    .where(FileRevision.file_id == file.id)
                    .order_by(FileRevision.revision_number)
                )
            ).all()
        )


async def test_a_generated_clip_is_edited_by_chaining_once_and_saved_as_its_next_revision(
    db_session_factory, backend: FakeVideoBackend
) -> None:
    context = await _context(db_session_factory)
    # Longer than an upload may be: chaining sends no video, so the limit doesn't apply.
    file, base = await _video(
        db_session_factory, context, duration_ms=12_000, generation=GENERATION
    )

    result = await run_scenario(
        db_session_factory,
        context,
        model=scripted_model(turns=[_edit(file, base), _edit(file, base), "Done."]),
    )

    assert result.run.status == "completed"
    [request] = backend.edits
    # The 1920x1080 source is kept at 1080p rather than Google's 720p default.
    assert (request.previous_id, request.video, request.resolution) == (
        "interaction-1",
        None,
        "1080p",
    )
    # The second call has the same tool call ID, so it returns the saved revision unpaid.
    first, second = result.tool_returns("edit_video")
    assert first["content"]["revision_id"] == second["content"]["revision_id"]
    original, edited = await _revisions(db_session_factory, context, file)
    assert str(edited.id) == first["content"]["revision_id"]
    assert edited.generation["external_id"] == "interaction-edit-1"
    assert edited.generation["source_revision_id"] == str(original.id)
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        [record] = (await db.scalars(select(MediaGeneration))).all()
        assert (record.task, record.status, record.revision_id) == (
            "edit_video",
            "saved",
            edited.id,
        )


async def test_a_muse_edit_chains_with_the_clips_shape_and_length_and_refuses_a_1080p_upload(
    db_session_factory, backend: FakeVideoBackend, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "META_AI_API_KEY", SecretStr("meta-key"))
    context = await _context(db_session_factory)
    made_by_muse = {**GENERATION, "route": "meta", "external_id": "video_1"}
    chained, chained_base = await _video(
        db_session_factory, context, duration_ms=12_400, generation=made_by_muse
    )
    filmed, filmed_base = await _video(db_session_factory, context, duration_ms=12_400)

    def edit(file: File, base: UUID, call_id: str):
        return file_tool_turn(
            "edit_video",
            file,
            call_id,
            instruction=INSTRUCTION,
            base_revision_id=str(base),
            model="muse-video-2",
        )

    await run_scenario(
        db_session_factory,
        context,
        model=scripted_model(
            turns=[
                edit(chained, chained_base, "chained"),
                edit(filmed, filmed_base, "filmed"),
                "Done.",
            ]
        ),
    )

    # Meta reads neither from the clip, and the 1920x1080 upload never reaches it.
    [request] = backend.edits
    assert (request.previous_id, request.aspect_ratio, request.duration_seconds) == (
        "video_1",
        "16:9",
        12,
    )


async def test_an_edit_whose_file_changed_meanwhile_is_kept_as_a_new_file(
    db_session_factory, backend: FakeVideoBackend
) -> None:
    context = await _context(db_session_factory)
    file, base = await _video(db_session_factory, context, duration_ms=5_000, generation=GENERATION)

    async def person_saves_a_new_version() -> None:
        async with db_session_factory() as db:
            await set_session_tenant_context(
                db, workspace_id=context.workspace_id, user_id=context.user_id
            )
            await append_file_revision(
                db,
                workspace=await db.get_one(Workspace, context.workspace_id),
                file_id=file.id,
                content=b"their own cut",
                actor=FileRevisionActor(user_id=context.user_id),
            )
            await db.commit()

    backend.during_wait = person_saves_a_new_version

    result = await run_scenario(
        db_session_factory, context, model=scripted_model(turns=[_edit(file, base), "Done."])
    )

    assert result.run.status == "completed"
    [output] = result.tool_returns("edit_video")
    assert output["content"]["file_id"] != str(file.id)
    assert "saved as a new File" in output["content"]["kept_as_new_file"]
    # The person's version stays current, and the paid edit is a File of its own.
    assert [item.size_bytes for item in await _revisions(db_session_factory, context, file)] == [
        len(b"cup.mp4"),
        len(b"their own cut"),
    ]
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        kept = await db.get_one(File, UUID(output["content"]["file_id"]))
        assert kept.name == "cup-edited.mp4"
        [record] = (await db.scalars(select(MediaGeneration))).all()
        assert (record.status, record.file_id) == ("saved", kept.id)


async def test_an_expired_chain_uploads_the_clip_instead(
    db_session_factory, backend: FakeVideoBackend
) -> None:
    backend.chain_expired = True
    context = await _context(db_session_factory)
    file, base = await _video(db_session_factory, context, duration_ms=9_500, generation=GENERATION)

    result = await run_scenario(
        db_session_factory, context, model=scripted_model(turns=[_edit(file, base), "Done."])
    )

    assert result.run.status == "completed"
    [request] = backend.edits
    assert (request.previous_id, request.video) == (None, b"cup.mp4")
    _, edited = await _revisions(db_session_factory, context, file)
    assert edited.size_bytes == len(CLIP)


async def test_an_uploaded_clip_over_ten_seconds_is_refused_before_any_paid_call(
    db_session_factory, backend: FakeVideoBackend
) -> None:
    context = await _context(db_session_factory)
    file, base = await _video(db_session_factory, context, duration_ms=10_030)

    result = await run_scenario(
        db_session_factory, context, model=scripted_model(turns=[_edit(file, base), "Done."])
    )

    assert result.run.status == "completed"
    assert backend.edits == []
    assert "cut_video_clips" in str([message.parts for message in result.messages])
    assert len(await _revisions(db_session_factory, context, file)) == 1
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        assert (await db.scalars(select(MediaGeneration))).all() == []


async def test_guide_images_for_a_model_without_them_are_refused_before_any_paid_call(
    db_session_factory, backend: FakeVideoBackend
) -> None:
    context = await _context(db_session_factory)
    file, base = await _video(db_session_factory, context, duration_ms=5_000, generation=GENERATION)
    frame = await persist_image(
        db_session_factory,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        name="frame.png",
    )
    guide = FileReference(entity_id=frame.id, label=frame.name).model_dump(mode="json")
    turn = file_tool_turn(
        "edit_video",
        file,
        instruction=INSTRUCTION,
        base_revision_id=str(base),
        image_file_ids=[guide],
    )

    result = await run_scenario(
        db_session_factory, context, model=scripted_model(turns=[turn, "Done."])
    )

    assert result.run.status == "completed"
    assert backend.edits == []
    assert "doesn't take guide images" in str([message.parts for message in result.messages])


async def test_a_stale_base_revision_sends_and_saves_nothing(
    db_session_factory, backend: FakeVideoBackend
) -> None:
    context = await _context(db_session_factory)
    file, _ = await _video(db_session_factory, context, duration_ms=5_000, generation=GENERATION)
    stale = UUID("00000000-0000-4000-8000-000000000001")

    result = await run_scenario(
        db_session_factory, context, model=scripted_model(turns=[_edit(file, stale), "Done."])
    )

    assert result.run.status == "completed"
    assert backend.edits == []
    assert "changed after you last saw it" in str([message.parts for message in result.messages])
    assert len(await _revisions(db_session_factory, context, file)) == 1


async def test_another_workspaces_video_is_refused_before_any_paid_call(
    db_session_factory, backend: FakeVideoBackend
) -> None:
    other = await build_scenario_agent(db_session_factory)
    foreign, base = await _video(
        db_session_factory, other, duration_ms=5_000, generation=GENERATION
    )
    context = await _context(db_session_factory)

    result = await run_scenario(
        db_session_factory, context, model=scripted_model(turns=[_edit(foreign, base), "Done."])
    )

    assert result.run.status == "completed"
    assert backend.edits == []
    assert "File not found" in str([message.parts for message in result.messages])


async def test_the_approval_estimates_the_edit_from_the_measured_clip(db_session_factory) -> None:
    context = await _context(db_session_factory)
    _file, base = await _video(db_session_factory, context, duration_ms=10_000)

    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        deps = SimpleNamespace(db=db, workspace=SimpleNamespace(id=context.workspace_id))
        display = await edit_video._display_args(
            deps, {"instruction": INSTRUCTION, "base_revision_id": str(base)}
        )

    # A 1920x1080 clip is priced at 1080p, and the clip read as input is billed too:
    # 10 s at $0.1043 output plus $0.0087 input a second.
    assert display["_estimates"] == {"omni-1.2-flash": "1.13"}
