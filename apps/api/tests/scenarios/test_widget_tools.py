# apps/api/tests/scenarios/test_widget_tools.py

"""Widget tools check content before saving and run without approval."""

import pytest
from sqlalchemy import select

from core.database import maintenance_async_db_session
from core.settings import settings
from models.artifacts import Artifact, ArtifactRevision
from models.workspace import Workspace
from services.artifacts import create_artifact
from services.artifacts.utils import artifact_revision_ref
from services.artifacts.widgets.schemas import WidgetSettings
from services.storage.factory import get_storage_provider
from tests.support.scenario import (
    ToolCall,
    ToolTurn,
    build_scenario_agent,
    run_scenario,
    scripted_model,
)
from tests.support.storage import reset_storage_provider_cache


@pytest.fixture(autouse=True)
def widget_storage(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "STORAGE_PROVIDER", "local_fs")
    monkeypatch.setattr(settings, "LOCAL_STORAGE_ROOT", str(tmp_path))
    reset_storage_provider_cache()
    yield
    reset_storage_provider_cache()


def _call(tool_name: str, **args) -> ToolTurn:
    return ToolTurn((ToolCall(tool_name, args),))


def _reference(artifact: Artifact) -> dict[str, str]:
    return {"entity_kind": "artifact", "entity_id": str(artifact.id), "label": artifact.title}


async def test_a_refused_widget_names_what_to_fix_and_the_next_try_is_saved(db_session_factory):
    context = await build_scenario_agent(db_session_factory)
    seen = []
    outside = '<script src="https://cdn.example.com/chart.js"></script>'
    model = scripted_model(
        seen_requests=seen,
        turns=[
            _call("create_widget", title="Launch", size="wide", content=outside),
            _call("create_widget", title="Launch", size="wide", content="<p>Soon</p>"),
            "The widget is ready.",
        ],
    )

    result = await run_scenario(db_session_factory, context, model=model)

    assert result.run.status == "completed"
    assert "cdn.example.com/chart.js" in str(seen[1][0][-1].parts)
    async with maintenance_async_db_session() as db:
        [artifact] = (
            await db.scalars(select(Artifact).where(Artifact.workspace_id == context.workspace_id))
        ).all()
        revision = await db.get(ArtifactRevision, artifact.current_version_id)
    assert artifact.artifact_type == "widget"
    assert artifact.conversation_id == context.conversation_id
    assert revision.live_settings == {"size": "wide"}


async def test_an_unattended_run_updates_only_a_widget_and_keeps_what_it_leaves_out(
    db_session_factory,
):
    # External writes need approval here. A widget can't be shared, so changing one doesn't.
    context = await build_scenario_agent(
        db_session_factory,
        trigger="scheduled",
        metadata={"envelope": {"side_effect_policy": "require_approval"}},
    )
    async with maintenance_async_db_session() as db:
        workspace = await db.get(Workspace, context.workspace_id)
        widget, _ = await create_artifact(
            db,
            workspace=workspace,
            title="Launch",
            artifact_type="widget",
            content="<p>Soon</p>",
            actor_user_id=context.user_id,
            widget=WidgetSettings(size="small"),
        )
        page, page_revision = await create_artifact(
            db,
            workspace=workspace,
            title="Report",
            artifact_type="html",
            content="<h1>Report</h1>",
            actor_user_id=context.user_id,
        )
        await db.commit()
    model = scripted_model(
        turns=[
            _call("update_widget", artifact_id=_reference(widget), size="large"),
            _call("update_widget", artifact_id=_reference(widget), title="Acme launch"),
            _call("update_widget", artifact_id=_reference(page), content="<p>Changed</p>"),
            "The widget is updated.",
        ],
    )

    result = await run_scenario(db_session_factory, context, model=model)

    assert result.run.status == "completed"
    async with maintenance_async_db_session() as db:
        changed = await db.get(Artifact, widget.id)
        revision = await db.get(ArtifactRevision, changed.current_version_id)
        unchanged_page = await db.get(Artifact, page.id)
    assert (changed.title, revision.revision_number) == ("Acme launch", 3)
    assert revision.live_settings == {"size": "large"}
    stored = await get_storage_provider().get_object(artifact_revision_ref(revision.object_key))
    assert stored == b"<p>Soon</p>"
    assert unchanged_page.current_version_id == page_revision.id
