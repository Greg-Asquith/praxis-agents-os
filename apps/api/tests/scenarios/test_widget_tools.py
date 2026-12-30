# apps/api/tests/scenarios/test_widget_tools.py

"""Widget tools check content before saving and run without approval."""

from uuid import uuid4

import pytest
from sqlalchemy import select

from core.database import maintenance_async_db_session
from core.settings import settings
from models.artifacts import Artifact, ArtifactRevision, LiveDataSnapshot
from models.conversation import Conversation
from models.user import User
from models.workspace import Workspace
from services.agents.runtime.tools.widget_sources import WidgetSourceInput
from services.artifacts import create_artifact
from services.artifacts.utils import artifact_revision_ref
from services.artifacts.widgets.schemas import (
    ArtifactSettings,
    WidgetAccount,
    WidgetPrompt,
    WidgetSettings,
    WidgetSlot,
    WidgetSource,
)
from services.storage.factory import get_storage_provider
from tests.factories import build_active_context_selection
from tests.support.account_reads import (
    CHANGE_TOOL,
    READ_TOOL,
    RUN_READ_TOOL,
    add_account,
    install_change_tool,
    install_fake_provider,
    install_run_read_tool,
)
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


async def test_a_scheduled_run_keeps_a_slot_up_to_date_and_writes_only_declared_ones(
    db_session_factory,
):
    context = await build_scenario_agent(
        db_session_factory,
        trigger="scheduled",
        metadata={"envelope": {"side_effect_policy": "require_approval"}},
    )
    async with maintenance_async_db_session() as db:
        workspace = await db.get(Workspace, context.workspace_id)
        widget, revision = await create_artifact(
            db,
            workspace=workspace,
            title="Orders",
            artifact_type="widget",
            content="<p>Orders</p>",
            actor_user_id=context.user_id,
            widget=WidgetSettings(
                size="small", slots=[WidgetSlot(key="orders", description="Open orders")]
            ),
        )
        await db.commit()
    seen = []
    write = {"artifact_id": _reference(widget)}
    model = scripted_model(
        seen_requests=seen,
        turns=[
            _call("set_widget_data", key="sales", data={"open": 1}, **write),
            _call("set_widget_data", key="orders", data=["x" * 70_000], **write),
            _call("set_widget_data", key="orders", data={"open": 1}, **write),
            _call(
                "set_widget_data",
                key="orders",
                # JSONB refuses NUL and NaN.
                data={"open": 4, "name": "Ac\x00me", "rate": float("nan")},
                **write,
            ),
            "The figures are saved.",
        ],
    )

    result = await run_scenario(db_session_factory, context, model=model)

    assert result.run.status == "completed"
    assert "Its slots: orders" in str(seen[1][0][-1].parts)
    assert "over the limit" in str(seen[2][0][-1].parts)
    async with maintenance_async_db_session() as db:
        [snapshot] = (
            await db.scalars(
                select(LiveDataSnapshot).where(LiveDataSnapshot.artifact_id == widget.id)
            )
        ).all()
        current = await db.get(Artifact, widget.id)
    assert (snapshot.source_key, snapshot.payload) == (
        "orders",
        {"open": 4, "name": "Acme", "rate": None},
    )
    assert snapshot.written_by_run_id == context.run_id
    assert current.current_version_id == revision.id


async def test_a_prompt_names_its_agent_and_an_empty_list_removes_a_slot(db_session_factory):
    context = await build_scenario_agent(db_session_factory)
    async with maintenance_async_db_session() as db:
        workspace = await db.get(Workspace, context.workspace_id)
        widget, _ = await create_artifact(
            db,
            workspace=workspace,
            title="Orders",
            artifact_type="widget",
            content="<p>Orders</p>",
            actor_user_id=context.user_id,
            widget=WidgetSettings(
                size="small",
                slots=[WidgetSlot(key="orders", description="Open orders")],
                prompts=[WidgetPrompt(key="old", text="Old")],
            ),
        )
        await db.commit()
    prompt = {"key": "review", "text": "Review the open orders"}
    model = scripted_model(
        turns=[
            _call(
                "update_widget", artifact_id=_reference(widget), slots=[], prompts=[prompt, prompt]
            ),
            _call("update_widget", artifact_id=_reference(widget), slots=[], prompts=[prompt]),
            "Done.",
        ],
    )

    result = await run_scenario(db_session_factory, context, model=model)

    assert result.run.status == "completed"
    async with maintenance_async_db_session() as db:
        changed = await db.get(Artifact, widget.id)
        revision = await db.get(ArtifactRevision, changed.current_version_id)
    assert revision.revision_number == 2
    assert revision.live_settings == {
        "size": "small",
        "prompts": [{**prompt, "agent_id": str(context.agent_id)}],
    }


def _visits(**overrides) -> dict:
    return {"key": "visits", "tool_name": READ_TOOL, "args": {"period": "week"}, **overrides}


async def test_a_source_is_read_once_before_a_widget_is_saved_with_it(
    db_session_factory, monkeypatch
):
    provider = install_fake_provider(monkeypatch)
    # Every session here shares one connection, which can't run two reads side by side.
    monkeypatch.setattr("services.agents.runtime.tools.widget_sources._CHECKS_AT_ONCE", 1)
    context = await build_scenario_agent(db_session_factory, tool_names=[READ_TOOL])
    async with maintenance_async_db_session() as db:
        user = await db.get(User, context.user_id)
        workspace = await db.get(Workspace, context.workspace_id)
        _, resource = await add_account(db, user=user, workspace=workspace)
        db.add(
            build_active_context_selection(
                workspace=workspace,
                conversation=await db.get(Conversation, context.conversation_id),
                resource=resource,
            )
        )
        await db.commit()
    switch = {
        "label": "Period",
        "default": "week",
        "options": [
            {"value": "week", "label": "Week", "args": {}},
            {"value": "month", "label": "Month", "args": {"period": "month"}},
        ],
    }
    widget = {
        "title": "Visits",
        "size": "small",
        "content": "<p id='v'></p><script>app.onData('visits', () => {})</script>",
    }
    seen = []
    model = scripted_model(
        seen_requests=seen,
        turns=[
            # A tool that isn't cleared for this, an argument it doesn't take, then a good one.
            _call("create_widget", sources=[_visits(tool_name="set_widget_data")], **widget),
            _call("create_widget", sources=[_visits(args={"month": 3})], **widget),
            _call("create_widget", sources=[_visits(switch=switch)], **widget),
            "The widget is ready.",
        ],
    )

    result = await run_scenario(db_session_factory, context, model=model)

    assert result.run.status == "completed"
    assert "can't be a source" in str(seen[1][0][-1].parts)
    assert "period" in str(seen[2][0][-1].parts)
    assert sorted(item["period"] for item in provider.requests) == ["month", "week"]
    async with maintenance_async_db_session() as db:
        [artifact] = (
            await db.scalars(select(Artifact).where(Artifact.workspace_id == context.workspace_id))
        ).all()
        revision = await db.get(ArtifactRevision, artifact.current_version_id)
        # Only a person who may read the account gets an answer, so none is saved here.
        assert (await db.scalars(select(LiveDataSnapshot))).all() == []
    [source] = revision.live_settings["sources"]
    assert source["agent_id"] == str(context.agent_id)
    assert source["account"]["integration_resource_id"] == str(resource.id)
    # What the provider returned is marked as untrusted when the model reads it.
    assert "UNTRUSTED_CONTENT" in str(seen[3][0][-1].parts)


async def test_a_source_with_no_account_is_read_through_a_run_of_its_own_before_it_is_saved(
    committed_db_session_factory, monkeypatch
):
    notes = install_run_read_tool(monkeypatch)
    context = await build_scenario_agent(committed_db_session_factory, tool_names=[RUN_READ_TOOL])
    source = {"key": "notes", "tool_name": RUN_READ_TOOL, "args": {"query": "renewal"}}
    seen = []
    model = scripted_model(
        seen_requests=seen,
        turns=[
            _call(
                "create_widget",
                title="Notes",
                size="small",
                content="<p id='n'></p><script>app.onData('notes', () => {})</script>",
                sources=[source],
            ),
            "The widget is ready.",
        ],
    )

    result = await run_scenario(committed_db_session_factory, context, model=model)

    assert result.run.status == "completed"
    [search] = notes.searches
    assert (search["query"], search["person"]) == ("renewal", context.user_id)
    assert search["run"] != context.run_id
    async with committed_db_session_factory() as db:
        [artifact] = (
            await db.scalars(select(Artifact).where(Artifact.workspace_id == context.workspace_id))
        ).all()
        revision = await db.get(ArtifactRevision, artifact.current_version_id)
    [saved] = revision.live_settings["sources"]
    assert "account" not in saved
    assert "UNTRUSTED_CONTENT" in str(seen[1][0][-1].parts)


async def test_an_html_artifact_is_checked_before_its_sources_are_read_and_keeps_its_settings(
    db_session_factory, monkeypatch
):
    provider = install_fake_provider(monkeypatch)
    context = await build_scenario_agent(db_session_factory, tool_names=[READ_TOOL])
    page = (
        "<!DOCTYPE html><html><head>{}</head><body><p id='v'></p><script>{}</script></body></html>"
    )
    async with maintenance_async_db_session() as db:
        user = await db.get(User, context.user_id)
        workspace = await db.get(Workspace, context.workspace_id)
        _, resource = await add_account(db, user=user, workspace=workspace)
        db.add(
            build_active_context_selection(
                workspace=workspace,
                conversation=await db.get(Conversation, context.conversation_id),
                resource=resource,
            )
        )
        tracker, _ = await create_artifact(
            db,
            workspace=workspace,
            title="Orders",
            artifact_type="html",
            content=page.format("", "app.onData('orders', () => {})"),
            actor_user_id=context.user_id,
            live=ArtifactSettings(slots=[WidgetSlot(key="orders", description="Open orders")]),
        )
        await db.commit()
    visits = {"title": "Visits", "artifact_type": "html", "data_sources": [_visits()]}
    reads = "app.onData('visits', () => {}, '#v')"
    seen = []
    model = scripted_model(
        seen_requests=seen,
        turns=[
            _call(
                "create_artifact",
                content=page.format('<link rel="preconnect" href="https://example.com">', reads),
                **visits,
            ),
            _call("create_artifact", content=page.format("", reads), **visits),
            _call(
                "update_artifact",
                artifact_id=_reference(tracker),
                content=page.format("<title>Orders</title>", "app.onData('orders', () => {})"),
            ),
            _call(
                "set_widget_data", artifact_id=_reference(tracker), key="orders", data={"open": 4}
            ),
            "Both are ready.",
        ],
    )

    result = await run_scenario(db_session_factory, context, model=model)

    assert result.run.status == "completed"
    assert "<link>" in str(seen[1][0][-1].parts)
    # The refused page spent no read, and the saved one read its source once.
    assert [item["period"] for item in provider.requests] == ["week"]
    async with maintenance_async_db_session() as db:
        saved = await db.scalar(
            select(Artifact).where(
                Artifact.workspace_id == context.workspace_id, Artifact.title == "Visits"
            )
        )
        visits_revision = await db.get(ArtifactRevision, saved.current_version_id)
        changed = await db.get(Artifact, tracker.id)
        tracker_revision = await db.get(ArtifactRevision, changed.current_version_id)
        [snapshot] = (
            await db.scalars(
                select(LiveDataSnapshot).where(LiveDataSnapshot.artifact_id == tracker.id)
            )
        ).all()
    [source] = visits_revision.live_settings["sources"]
    assert source["account"]["integration_resource_id"] == str(resource.id)
    assert (tracker_revision.revision_number, tracker_revision.live_settings) == (
        2,
        {"slots": [{"key": "orders", "description": "Open orders"}]},
    )
    assert snapshot.payload == {"open": 4}


async def test_a_lookup_is_typed_by_its_tool_and_read_once_with_its_example(
    db_session_factory, monkeypatch
):
    provider = install_fake_provider(monkeypatch)
    context = await build_scenario_agent(db_session_factory, tool_names=[READ_TOOL])
    async with maintenance_async_db_session() as db:
        workspace = await db.get(Workspace, context.workspace_id)
        _, resource = await add_account(
            db, user=await db.get(User, context.user_id), workspace=workspace
        )
        db.add(
            build_active_context_selection(
                workspace=workspace,
                conversation=await db.get(Conversation, context.conversation_id),
                resource=resource,
            )
        )
        await db.commit()

    def lookup(example):
        inputs = [{"name": "period", "label": "Period", "example": example}]
        return {"key": "by_period", "tool_name": READ_TOOL, "args": {}, "inputs": inputs}

    script = "<script>app.form('#f', 'by_period', () => {}, '#r')</script>"
    page = f"<!DOCTYPE html><html><body><div id='f'></div><div id='r'></div>{script}</body></html>"
    model = scripted_model(
        turns=[
            _call(
                "create_widget",
                title="Find",
                size="small",
                content=script,
                sources=[lookup("week")],
            ),
            # The tool takes text for a period, so a number can't be its example.
            _call(
                "create_artifact",
                title="Find",
                artifact_type="html",
                content=page,
                data_sources=[lookup(7)],
            ),
            _call(
                "create_artifact",
                title="Find",
                artifact_type="html",
                content=page,
                data_sources=[lookup("month")],
            ),
            "The page is ready.",
        ],
    )

    result = await run_scenario(db_session_factory, context, model=model)

    assert result.run.status == "completed"
    assert [item["period"] for item in provider.requests] == ["month"]
    async with maintenance_async_db_session() as db:
        [artifact] = (
            await db.scalars(select(Artifact).where(Artifact.workspace_id == context.workspace_id))
        ).all()
        revision = await db.get(ArtifactRevision, artifact.current_version_id)
    assert artifact.artifact_type == "html"
    [saved] = revision.live_settings["sources"]
    assert saved["inputs"] == [{"name": "period", "label": "Period", "example": "month"}]


async def test_an_action_is_typed_by_its_tool_and_saved_without_calling_it(
    db_session_factory, monkeypatch
):
    install_fake_provider(monkeypatch)
    changes = install_change_tool(monkeypatch)
    context = await build_scenario_agent(db_session_factory, tool_names=[READ_TOOL, CHANGE_TOOL])

    def action(tool_name, key="add_note"):
        inputs = [{"name": "text", "label": "Note", "example": "Call Dana"}]
        return {
            "key": key,
            "label": "Add Note",
            "tool_name": tool_name,
            "args": {"folder": "inbox"},
            "inputs": inputs,
        }

    def page(key):
        script = f"<script>app.actionForm('#f', '{key}')</script>"
        return f"<!DOCTYPE html><html><body><div id='f'></div>{script}</body></html>"

    def create(content, actions):
        return _call(
            "create_artifact", title="Notes", artifact_type="html", content=content, actions=actions
        )

    model = scripted_model(
        turns=[
            # A read changes nothing, so it can't be an action.
            create(page("add_note"), [action(READ_TOOL)]),
            # The page asks for a change the version doesn't declare.
            create(page("delete_all"), [action(CHANGE_TOOL)]),
            create(page("add_note"), [action(CHANGE_TOOL)]),
            "The page is ready.",
        ],
    )

    result = await run_scenario(db_session_factory, context, model=model)

    assert result.run.status == "completed"
    assert changes.made == []
    async with maintenance_async_db_session() as db:
        [artifact] = (
            await db.scalars(select(Artifact).where(Artifact.workspace_id == context.workspace_id))
        ).all()
        revision = await db.get(ArtifactRevision, artifact.current_version_id)
    [saved] = revision.live_settings["actions"]
    assert (saved["tool_name"], saved["args"]) == (CHANGE_TOOL, {"folder": "inbox"})
    assert saved["agent_id"] == str(context.agent_id)
    assert saved["inputs"] == [{"name": "text", "label": "Note", "example": "Call Dana"}]


async def test_a_model_call_is_saved_only_when_the_page_asks_with_a_declared_key(
    db_session_factory,
):
    context = await build_scenario_agent(db_session_factory, tool_names=[])
    declared = [{"key": "summarise", "label": "Summarise", "instructions": "Sum up the rows."}]

    def create(key):
        script = f"<script>go.onclick = () => app.model('{key}', rows)</script>"
        return _call(
            "create_artifact",
            title="Visits",
            artifact_type="html",
            content=f"<!DOCTYPE html><html><body><button id='go'>Go</button>{script}</body></html>",
            model_calls=declared,
        )

    model = scripted_model(turns=[create("draft"), create("summarise"), "The page is ready."])

    result = await run_scenario(db_session_factory, context, model=model)

    assert result.run.status == "completed"
    async with maintenance_async_db_session() as db:
        [artifact] = (
            await db.scalars(select(Artifact).where(Artifact.workspace_id == context.workspace_id))
        ).all()
        revision = await db.get(ArtifactRevision, artifact.current_version_id)
    assert revision.live_settings == {"model_calls": declared}


async def test_an_agent_reads_a_widgets_settings_in_the_form_it_saves_them(db_session_factory):
    context = await build_scenario_agent(db_session_factory, tool_names=[])
    declared = _visits(
        account="Example site",
        refresh_minutes=60,
        switch={
            "label": "Period",
            "default": "week",
            "options": [
                {"value": "week", "label": "Week", "args": {}},
                {"value": "month", "label": "Month", "args": {"period": "month"}},
            ],
        },
    )
    account = WidgetAccount(
        integration_resource_id=uuid4(), provider_key="test_provider", display_name="Example site"
    )
    source = WidgetSource(**{**declared, "account": account, "agent_id": context.agent_id})
    async with maintenance_async_db_session() as db:
        artifact, _ = await create_artifact(
            db,
            workspace=await db.get(Workspace, context.workspace_id),
            title="Visits",
            artifact_type="widget",
            content="<p>Visits</p>",
            actor_user_id=context.user_id,
            widget=WidgetSettings(size="small", sources=[source]),
        )
        await db.commit()
    seen = []
    model = scripted_model(
        seen_requests=seen,
        turns=[_call("read_artifact", artifact_id=_reference(artifact)), "It shows visits."],
    )

    await run_scenario(db_session_factory, context, model=model)

    [returned] = seen[1][0][-1].parts
    [read] = returned.content["widget"]["sources"]
    assert read == declared
    WidgetSourceInput.model_validate(read)
