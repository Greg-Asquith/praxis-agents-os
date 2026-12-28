# apps/api/tests/routes/artifacts/test_artifact_data_routes.py

"""An HTML Artifact reads for the person who has it open, from an account or through a run."""

import asyncio
from uuid import uuid4

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.auth.sessions import session_manager
from core.database import maintenance_async_db_session
from core.settings import settings
from models.agent import Agent
from models.agent_run import AgentRun
from models.ai_usage_event import AIUsageEvent
from models.artifacts import Artifact, LiveDataSnapshot
from models.files import File
from models.user import User
from models.workspace import Workspace
from services.agent_runs.domain import RUN_STATUS_COMPLETED, RUN_TRIGGER_ARTIFACT
from services.agents.runtime.tools.registry import get_runtime_tool_definition
from services.artifacts.widgets import look_up_source
from services.artifacts.widgets.run_artifact_call import run_artifact_call
from services.integrations.account_reads.authorize_account_read import allowed_read_tool
from services.integrations.account_reads.domain import AccountReader, AuthorizedRunRead
from tests.factories import (
    build_artifact,
    build_artifact_revision,
    build_user,
    build_workspace,
    build_workspace_membership,
)
from tests.support.account_reads import (
    READ_TOOL,
    RUN_READ_TOOL,
    FakeNotes,
    FakeProvider,
    add_account,
    install_fake_provider,
    install_run_read_tool,
)
from tests.support.auth import bearer_headers


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> FakeProvider:
    return install_fake_provider(monkeypatch)


@pytest.fixture
def notes(monkeypatch: pytest.MonkeyPatch) -> FakeNotes:
    return install_run_read_tool(monkeypatch)


async def _build(
    db: AsyncSession, *, shared: bool = True, agent_tools: tuple[str, ...] = (READ_TOOL,)
) -> tuple[Workspace, Artifact, dict]:
    """One workspace with an Artifact that reads an account, and a member who didn't connect it.

    Its `notes` source reads no account, so it goes through an Artifact run.
    """
    owner = build_user(email=f"owner-{uuid4().hex}@example.com")
    viewer = build_user(email=f"viewer-{uuid4().hex}@example.com")
    workspace = build_workspace(slug=f"artifact-data-{uuid4().hex[:8]}")
    db.add_all([owner, workspace])
    await db.flush()
    db.add(build_workspace_membership(workspace_id=workspace.id, user_id=owner.id))
    agent = Agent(
        name="Reporter",
        slug=f"reporter-{uuid4().hex[:8]}",
        instructions="Report.",
        workspace_id=workspace.id,
        created_by=owner.id,
        tool_names=list(agent_tools),
    )
    db.add(agent)
    _, resource = await add_account(db, user=owner, workspace=workspace if shared else None)
    artifact = build_artifact(workspace=workspace, title="Visits")
    db.add_all([artifact, viewer])
    await db.flush()
    db.add(build_workspace_membership(workspace_id=workspace.id, user_id=viewer.id))
    await db.flush()
    source = {
        "key": "visits",
        "tool_name": READ_TOOL,
        "args": {"period": "week"},
        "account": {
            "integration_resource_id": str(resource.id),
            "provider_key": "test_provider",
            "display_name": resource.display_name,
        },
        "agent_id": str(agent.id),
    }
    through_run = [
        {
            "key": key,
            "tool_name": RUN_READ_TOOL,
            "args": {"query": key},
            "agent_id": str(agent.id),
        }
        for key in ("notes", "notes_two", "notes_three")
    ]
    lookup = {
        **source,
        "key": "by_period",
        "args": {},
        "inputs": [{"name": "period", "label": "Period", "example": "week"}],
    }
    revision = build_artifact_revision(
        artifact=artifact,
        created_by_agent_id=agent.id,
        live_settings={"sources": [source, lookup, *through_run]},
    )
    db.add(revision)
    await db.flush()
    artifact.current_version_id = revision.id
    session = await session_manager.create_session(db, str(viewer.id))
    await db.commit()
    headers = {**bearer_headers(session["session_token"]), "X-Workspace": workspace.slug}
    return workspace, artifact, headers


async def _read(
    client: AsyncClient,
    artifact: Artifact,
    headers: dict,
    version_id=None,
    key: str = "visits",
    values: dict | None = None,
):
    return await client.post(
        f"/api/v1/artifacts/{artifact.id}/data",
        headers=headers,
        json={
            "version_id": str(version_id or artifact.current_version_id),
            "key": key,
            **({} if values is None else {"values": values}),
        },
    )


async def test_a_member_reads_the_current_version_and_nobody_outside_the_workspace_does(
    db_session: AsyncSession, db_async_client: AsyncClient, provider: FakeProvider
) -> None:
    _, artifact, headers = await _build(db_session)
    _, _, outside_headers = await _build(db_session)
    first_version_id = artifact.current_version_id

    read = (await _read(db_async_client, artifact, headers)).json()
    outside = await _read(db_async_client, artifact, outside_headers)

    assert (read["data"]["visits"], read["problem"]) == (10, None)
    assert outside.status_code == 404
    assert len(provider.requests) == 1

    revision = build_artifact_revision(artifact=artifact, revision_number=2, live_settings=None)
    db_session.add(revision)
    await db_session.flush()
    artifact.current_version_id = revision.id
    await db_session.commit()
    stale = (await _read(db_async_client, artifact, headers, first_version_id)).json()
    plain = await _read(db_async_client, artifact, headers)

    # A saved answer is not a way around the check on the version.
    assert (stale["data"], stale["problem"]) == (None, "old_version")
    assert plain.status_code == 404
    assert len(provider.requests) == 1


async def test_a_member_with_no_access_to_the_account_gets_no_data(
    db_session: AsyncSession, db_async_client: AsyncClient, provider: FakeProvider
) -> None:
    _, artifact, headers = await _build(db_session, shared=False)

    refused = (await _read(db_async_client, artifact, headers)).json()

    assert (refused["data"], refused["problem"]) == (None, "no_access")
    assert provider.requests == []


async def test_an_artifact_shared_with_every_workspace_has_no_data(
    db_session: AsyncSession, db_async_client: AsyncClient, provider: FakeProvider
) -> None:
    workspace, _, headers = await _build(db_session)
    async with maintenance_async_db_session() as db:
        shared = build_artifact(workspace=workspace, workspace_id=None, scope="platform")
        db.add(shared)
        await db.flush()
        revision = build_artifact_revision(
            artifact=shared,
            scope="platform",
            is_published=True,
            object_key=f"platform/artifacts/{shared.id}/{uuid4()}.html",
            live_settings={"slots": [{"key": "visits", "description": "Visits"}]},
        )
        db.add(revision)
        await db.flush()
        shared.current_version_id = revision.id
        shared.published_version_id = revision.id
        shared.is_published = True

    assert (await _read(db_async_client, shared, headers)).status_code == 404


async def test_a_lookup_reads_with_the_values_given_and_saves_nothing(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    provider: FakeProvider,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, artifact, headers = await _build(db_session)

    async def look_up(values: dict | None, key: str = "by_period"):
        return await _read(db_async_client, artifact, headers, key=key, values=values)

    refused = [
        await look_up(None),
        await look_up({}),
        await look_up({"period": 7}),
        await look_up({"period": "month", "account": "site-2"}),
        # A source with no inputs takes no values, so its fixed arguments stay as saved.
        await look_up({"period": "month"}, key="visits"),
    ]
    first = (await look_up({"period": "month"})).json()
    again = (await look_up({"period": "month"})).json()

    assert [response.status_code for response in refused] == [400] * 5
    assert (first["data"]["visits"], first["problem"]) == (10, None)
    # Read on every call, and never saved.
    assert [item["period"] for item in provider.requests] == ["month", "month"]
    assert again["saved_at"] != first["saved_at"]
    saved = await db_session.scalars(select(LiveDataSnapshot.source_key))
    assert saved.all() == []

    monkeypatch.setattr(look_up_source, "LOOKUPS_PER_MINUTE", 2)
    limited = (await look_up({"period": "year"})).json()
    assert (limited["data"], limited["problem"]) == (None, "lookup_limit")
    assert len(provider.requests) == 2


async def test_a_source_with_no_account_reads_through_a_run_nobody_can_open(
    db_session: AsyncSession, db_async_client: AsyncClient, notes: FakeNotes
) -> None:
    _, artifact, headers = await _build(db_session, agent_tools=(RUN_READ_TOOL,))

    read = (await _read(db_async_client, artifact, headers, key="notes")).json()
    again = (await _read(db_async_client, artifact, headers, key="notes")).json()

    # A script reads the text itself, so the frame for a model is gone.
    assert read["problem"] is None
    assert read["data"] == {"query": "notes", "notes": ["Renewal is due in May."]}
    assert again["saved_at"] == read["saved_at"]
    assert len(notes.searches) == 1

    run = await db_session.get(AgentRun, notes.searches[0]["run"])
    assert (run.trigger, run.status) == (RUN_TRIGGER_ARTIFACT, RUN_STATUS_COMPLETED)
    listed = await db_async_client.get("/api/v1/conversations/", headers=headers)
    opened = await db_async_client.get(
        f"/api/v1/conversations/{run.conversation_id}", headers=headers
    )
    assert listed.json()["conversations"] == []
    assert opened.status_code == 404
    # No language model took part, so the run costs nothing.
    usage = await db_session.scalars(select(AIUsageEvent.id).where(AIUsageEvent.run_id == run.id))
    assert usage.all() == []
    # The answer is this person's own. Another member reads again as themselves.
    saved = await db_session.scalar(
        select(LiveDataSnapshot).where(LiveDataSnapshot.source_key == "notes")
    )
    assert (saved.user_id, saved.connection_id) == (run.user_id, None)


async def test_an_agent_without_the_tool_starts_no_run(
    db_session: AsyncSession, db_async_client: AsyncClient, notes: FakeNotes
) -> None:
    _, artifact, headers = await _build(db_session)

    refused = (await _read(db_async_client, artifact, headers, key="notes")).json()

    assert (refused["data"], refused["problem"]) == (None, "tool_off")
    assert notes.searches == []
    runs = await db_session.scalars(
        select(AgentRun.id).where(AgentRun.trigger == RUN_TRIGGER_ARTIFACT)
    )
    assert runs.all() == []


async def test_a_tool_every_agent_has_needs_no_selection_to_be_read_through_a_run(
    db_session: AsyncSession,
) -> None:
    workspace, _, _ = await _build(db_session)
    agent = await db_session.scalar(select(Agent).where(Agent.workspace_id == workspace.id))
    person = await db_session.get(User, agent.created_by)
    reader = AccountReader(user=person, workspace=workspace, agent_id=agent.id, source_key="kb")

    tool = await allowed_read_tool(
        db_session, reader=reader, tool_name="search_knowledge", through_run=True
    )

    assert tool.name == "search_knowledge"


async def test_an_answer_over_the_size_limit_is_refused_whole(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    notes: FakeNotes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, artifact, headers = await _build(db_session, agent_tools=(RUN_READ_TOOL,))
    monkeypatch.setattr(settings, "WIDGET_DATA_MAX_BYTES", 1024)
    notes.notes = "x" * 2048

    read = (await _read(db_async_client, artifact, headers, key="notes")).json()

    assert (read["data"], read["problem"]) == (None, "too_large")
    files = await db_session.scalars(
        select(File.id).where(File.workspace_id == artifact.workspace_id)
    )
    assert files.all() == []


async def test_one_person_has_two_artifact_runs_under_way_at_most(
    committed_db_session_factory, notes: FakeNotes
) -> None:
    async with committed_db_session_factory() as db:
        workspace, _, _ = await _build(db, agent_tools=(RUN_READ_TOOL,))
        agent = await db.scalar(select(Agent).where(Agent.workspace_id == workspace.id))
        person = await db.get(User, agent.created_by)
    read = AuthorizedRunRead(
        reader=AccountReader(
            user=person, workspace=workspace, agent_id=agent.id, source_key="notes"
        ),
        definition=get_runtime_tool_definition(RUN_READ_TOOL),
    )
    notes.gate = asyncio.Event()

    calls = [
        asyncio.create_task(run_artifact_call(read, args={"query": str(number)}))
        for number in range(3)
    ]
    async with asyncio.timeout(10):
        await notes.started.acquire()
        await notes.started.acquire()
    # The only way to see that a third run isn't started is to give it time to.
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(notes.started.acquire(), timeout=0.2)
    notes.gate.set()
    answers = await asyncio.gather(*calls)

    assert sorted(answer["query"] for answer in answers) == ["0", "1", "2"]
