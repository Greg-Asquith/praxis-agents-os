# apps/api/tests/routes/home/test_widget_account_data.py

"""A widget reads a connected account for the person looking, after every check."""

import asyncio
from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.auth.sessions import session_manager
from core.exceptions.integration import IntegrationRateLimitError
from core.settings import settings
from models.agent import Agent
from models.artifacts import Artifact, LiveDataSnapshot
from models.audit_event import AuditEvent
from models.integrations import IntegrationConnection, IntegrationResource
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.agent_runs import create_agent_run
from services.artifacts.widgets import get_source_data as source_data
from services.artifacts.widgets.schemas import WidgetSource
from services.integrations.account_reads.domain import AccountReader
from tests.factories import (
    build_artifact,
    build_artifact_revision,
    build_conversation,
    build_user,
    build_workspace,
    build_workspace_membership,
)
from tests.support.account_reads import (
    READ_TOOL,
    FakeProvider,
    add_account,
    install_fake_provider,
)
from tests.support.auth import bearer_headers

URL = "/api/v1/home/widgets"


@dataclass
class _Home:
    """One workspace with an agent, a connected account, and a widget that reads it."""

    db: AsyncSession
    workspace: Workspace
    owner: User
    agent: Agent
    connection: IntegrationConnection
    resource: IntegrationResource
    widget: Artifact

    async def member(self, *, on_home: bool = True) -> tuple[User, WorkspaceMembership, dict]:
        user = build_user(email=f"viewer-{uuid4().hex}@example.com")
        membership = build_workspace_membership(workspace_id=self.workspace.id, user_id=user.id)
        self.db.add_all([user, membership])
        await self.db.flush()
        if on_home:
            membership.home_widgets = [{"artifact_id": str(self.widget.id), "size": "wide"}]
        session = await session_manager.create_session(self.db, str(user.id))
        await self.db.commit()
        headers = bearer_headers(session["session_token"])
        headers["X-Workspace"] = self.workspace.slug
        return user, membership, headers


def _source(agent: Agent, resource: IntegrationResource) -> dict:
    return {
        "key": "visits",
        "tool_name": READ_TOOL,
        "args": {"period": "week"},
        "account": {
            "integration_resource_id": str(resource.id),
            "provider_key": "test_provider",
            "display_name": resource.display_name,
        },
        "agent_id": str(agent.id),
        "switch": {
            "label": "Period",
            "default": "week",
            "options": [
                {"value": "week", "label": "Week", "args": {}},
                {"value": "month", "label": "Month", "args": {"period": "month"}},
            ],
        },
    }


async def _build_home(db: AsyncSession, *, shared: bool = True) -> _Home:
    owner = build_user(email=f"owner-{uuid4().hex}@example.com")
    workspace = build_workspace(slug=f"account-{uuid4().hex[:8]}")
    db.add_all([owner, workspace])
    await db.flush()
    db.add(build_workspace_membership(workspace_id=workspace.id, user_id=owner.id))
    agent = Agent(
        name="Reporter",
        slug=f"reporter-{uuid4().hex[:8]}",
        instructions="Report.",
        workspace_id=workspace.id,
        created_by=owner.id,
        tool_names=[READ_TOOL],
    )
    db.add(agent)
    connection, resource = await add_account(
        db, user=owner, workspace=workspace if shared else None
    )
    widget = build_artifact(workspace=workspace, artifact_type="widget", title="Visits")
    db.add(widget)
    await db.flush()
    revision = build_artifact_revision(
        artifact=widget,
        created_by_agent_id=agent.id,
        live_settings={"size": "wide", "sources": [_source(agent, resource)]},
    )
    db.add(revision)
    await db.flush()
    widget.current_version_id = revision.id
    await db.commit()
    return _Home(db, workspace, owner, agent, connection, resource, widget)


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> FakeProvider:
    return install_fake_provider(monkeypatch)


async def _read(client: AsyncClient, home: _Home, headers: dict, **body):
    return await client.post(
        f"{URL}/{home.widget.id}/data",
        headers=headers,
        json={"version_id": str(home.widget.current_version_id), "key": "visits", **body},
    )


async def test_people_on_one_connection_share_an_answer_read_as_the_first_of_them(
    db_session: AsyncSession, db_async_client: AsyncClient, provider: FakeProvider
) -> None:
    home = await _build_home(db_session)
    viewer, _, headers = await home.member()
    _, _, teammate_headers = await home.member()

    first = (await _read(db_async_client, home, headers)).json()
    second = (await _read(db_async_client, home, teammate_headers)).json()
    month = (await _read(db_async_client, home, headers, option="month")).json()

    # The script gets plain values, with no untrusted-content wrapper.
    assert first["data"] == {"visits": 10, "page": "<b>Home</b>"}
    assert (first["option"], first["problem"], second) == ("week", None, first)
    assert month["option"] == "month"
    assert [(item["period"], item["person"]) for item in provider.requests] == [
        ("week", viewer.id),
        ("month", viewer.id),
    ]
    assert not any(item["open_transaction"] for item in provider.requests)
    events = (
        await db_session.scalars(
            select(AuditEvent).where(
                AuditEvent.workspace_id == home.workspace.id, AuditEvent.tool_name == READ_TOOL
            )
        )
    ).all()
    assert len(events) == 2
    event = events[0]
    assert (event.actor_type, event.actor_id) == ("user", str(viewer.id))
    assert "run_id" not in event.details
    assert event.details["artifact_id"] == str(home.widget.id)
    assert event.details["source_key"] == "visits"
    assert "week" not in str(event.details) + event.summary


async def test_home_keeps_each_persons_rate_and_choice_and_shows_what_is_read(
    db_session: AsyncSession, db_async_client: AsyncClient, provider: FakeProvider
) -> None:
    home = await _build_home(db_session)
    _, _, headers = await home.member(on_home=False)
    item = {
        "artifact_id": str(home.widget.id),
        "size": "small",
        "refresh_minutes": 15,
        "options": {"visits": "month"},
    }

    # A choice left from an older version isn't sent back, so they can't pile up to the limit.
    sent = {**item, "options": {**item["options"], "removed": "week"}}
    await db_async_client.put(URL, headers=headers, json={"items": [sent]})
    [listed] = (await db_async_client.get(URL, headers=headers)).json()["items"]
    data = (await _read(db_async_client, home, headers)).json()

    assert {key: listed[key] for key in item} == item
    [source] = listed["sources"]
    assert (source["account_label"], source["switch_label"]) == ("Example site", "Period")
    # A person sees what is read, and the page never gets the tool's name or arguments to change.
    assert "tool_name" not in source
    assert "args" not in source
    assert (data["option"], data["refresh_minutes"]) == ("month", 15)
    assert provider.requests[0]["period"] == "month"


async def _remove_from_home(home: _Home, membership: WorkspaceMembership) -> None:
    membership.home_widgets = []


async def _remove_tool(home: _Home, _membership: WorkspaceMembership) -> None:
    home.agent.tool_names = []


async def _require_approval(home: _Home, _membership: WorkspaceMembership) -> None:
    home.agent.tool_policies = {READ_TOOL: "approval"}


async def _delete_agent(home: _Home, _membership: WorkspaceMembership) -> None:
    home.agent.deleted = True


async def _turn_off_account(home: _Home, _membership: WorkspaceMembership) -> None:
    home.resource.enabled = False


async def _expire_connection(home: _Home, _membership: WorkspaceMembership) -> None:
    home.connection.status = "needs_reauth"


async def _save_new_version(home: _Home, _membership: WorkspaceMembership) -> None:
    revision = build_artifact_revision(
        artifact=home.widget, revision_number=2, live_settings={"size": "wide"}
    )
    home.db.add(revision)
    await home.db.flush()
    # The request still names the version the page was opened with.
    await home.db.execute(
        update(Artifact)
        .where(Artifact.id == home.widget.id)
        .values(current_version_id=revision.id)
        .execution_options(synchronize_session=False)
    )


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (_remove_from_home, "not_on_home"),
        (_save_new_version, "old_version"),
        (_remove_tool, "tool_off"),
        (_require_approval, "tool_off"),
        (_delete_agent, "tool_off"),
        (_turn_off_account, "no_access"),
        (_expire_connection, "not_connected"),
    ],
)
async def test_a_saved_answer_is_not_a_way_around_a_check(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    provider: FakeProvider,
    change,
    problem: str,
) -> None:
    home = await _build_home(db_session)
    _, membership, headers = await home.member()
    assert (await _read(db_async_client, home, headers)).json()["problem"] is None

    await change(home, membership)
    await db_session.commit()
    refused = (await _read(db_async_client, home, headers)).json()

    assert (refused["data"], refused["saved_at"], refused["problem"]) == (None, None, problem)
    assert len(provider.requests) == 1


async def test_a_person_with_no_access_never_reads_through_the_owners_connection(
    db_session: AsyncSession, db_async_client: AsyncClient, provider: FakeProvider
) -> None:
    home = await _build_home(db_session, shared=False)
    _, _, headers = await home.member()
    other = await _build_home(db_session)
    _, _, other_headers = await other.member()

    assert (await _read(db_async_client, home, headers)).json()["problem"] == "no_access"
    assert (await _read(db_async_client, home, other_headers)).status_code == 404
    unknown = await _read(db_async_client, home, headers, option="year")
    assert unknown.status_code == 400
    assert provider.requests == []


async def test_an_answer_from_a_persons_own_connection_is_saved_as_theirs(
    db_session: AsyncSession, db_async_client: AsyncClient, provider: FakeProvider
) -> None:
    home = await _build_home(db_session, shared=False)
    membership = await db_session.scalar(
        select(WorkspaceMembership).where(WorkspaceMembership.user_id == home.owner.id)
    )
    membership.home_widgets = [{"artifact_id": str(home.widget.id), "size": "wide"}]
    session = await session_manager.create_session(db_session, str(home.owner.id))
    await db_session.commit()
    headers = {**bearer_headers(session["session_token"]), "X-Workspace": home.workspace.slug}

    first = (await _read(db_async_client, home, headers)).json()
    again = (await _read(db_async_client, home, headers)).json()

    assert (first["data"], again) == ({"visits": 10, "page": "<b>Home</b>"}, first)
    assert len(provider.requests) == 1
    # Row-level security shows a row with a person on it to that person only.
    owners = await db_session.scalars(
        select(LiveDataSnapshot.user_id).where(LiveDataSnapshot.artifact_id == home.widget.id)
    )
    assert owners.all() == [home.owner.id]


async def test_a_member_on_the_workspace_default_reads_with_their_own_access(
    db_session: AsyncSession, db_async_client: AsyncClient, provider: FakeProvider
) -> None:
    shared = await _build_home(db_session)
    private = await _build_home(db_session, shared=False)
    for home in (shared, private):
        home.workspace.default_home_widgets = [
            {"artifact_id": str(home.widget.id), "size": "wide", "refresh_minutes": 15}
        ]
    viewer, _, headers = await shared.member(on_home=False)
    _, _, private_headers = await private.member(on_home=False)

    read = (await _read(db_async_client, shared, headers)).json()
    assert (read["problem"], read["refresh_minutes"]) == (None, 15)
    refused = (await _read(db_async_client, private, private_headers)).json()
    assert (refused["data"], refused["problem"]) == (None, "no_access")
    assert [item["person"] for item in provider.requests] == [viewer.id]


async def test_only_the_run_owner_sees_data_before_the_widget_is_on_home(
    db_session: AsyncSession, db_async_client: AsyncClient, provider: FakeProvider
) -> None:
    home = await _build_home(db_session)
    owner, _, headers = await home.member(on_home=False)
    _, _, teammate_headers = await home.member(on_home=False)
    conversation = build_conversation(
        user=owner, workspace=home.workspace, active_agent_id=home.agent.id
    )
    db_session.add(conversation)
    await db_session.flush()
    run = await create_agent_run(
        db_session,
        conversation_id=conversation.id,
        agent_id=home.agent.id,
        workspace_id=home.workspace.id,
        user_id=owner.id,
        trigger="interactive",
    )
    home.widget.run_id = run.id
    await db_session.commit()

    refused = (await _read(db_async_client, home, teammate_headers)).json()
    assert refused["problem"] == "not_on_home"
    assert (await _read(db_async_client, home, headers)).json()["data"] is not None


async def test_a_failed_refresh_counts_and_keeps_the_last_answer(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    provider: FakeProvider,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "WIDGET_DATA_DAILY_READ_LIMIT", 3)
    home = await _build_home(db_session)
    _, _, headers = await home.member()
    saved = (await _read(db_async_client, home, headers)).json()
    # A refresh straight after a read gets the same answer.
    assert (await _read(db_async_client, home, headers, refresh=True)).json() == saved
    assert len(provider.requests) == 1

    monkeypatch.setattr(source_data, "_REFRESH_FLOOR", timedelta(0))
    problems = []
    provider.error = IntegrationRateLimitError("Slow down", provider_key="test_provider")
    problems.append((await _read(db_async_client, home, headers, refresh=True)).json())
    provider.error = None
    provider.visits = "x" * settings.WIDGET_DATA_MAX_BYTES
    problems.append((await _read(db_async_client, home, headers, refresh=True)).json())
    problems.append((await _read(db_async_client, home, headers, refresh=True)).json())

    assert [item["problem"] for item in problems] == ["rate_limited", "too_large", "daily_limit"]
    assert all(item["data"] == saved["data"] for item in problems)
    assert all(item["saved_at"] == saved["saved_at"] for item in problems)
    assert len(provider.requests) == 3


async def test_an_answer_saved_for_other_arguments_is_not_shown(
    db_session: AsyncSession, db_async_client: AsyncClient, provider: FakeProvider
) -> None:
    home = await _build_home(db_session)
    _, _, headers = await home.member()
    await _read(db_async_client, home, headers)
    await db_session.execute(
        update(LiveDataSnapshot)
        .where(LiveDataSnapshot.artifact_id == home.widget.id)
        .values(source_hash="0" * 64)
    )
    await db_session.commit()

    await _read(db_async_client, home, headers)

    assert len(provider.requests) == 2


async def test_viewers_at_the_same_time_wait_for_one_read(
    committed_db_session_factory, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with committed_db_session_factory() as db:
        home = await _build_home(db)
        viewers = [(await home.member())[0] for _ in range(3)]
    source = WidgetSource.model_validate(_source(home.agent, home.resource))
    provider.gate = asyncio.Event()
    waiting = asyncio.Semaphore(0)
    read_once = source_data._read_once

    async def arrive(*args, **kwargs):
        waiting.release()
        return await read_once(*args, **kwargs)

    monkeypatch.setattr(source_data, "_read_once", arrive)

    async def view(user: User):
        async with committed_db_session_factory() as db:
            return await source_data.get_source_data(
                db,
                reader=AccountReader(
                    user=user,
                    workspace=home.workspace,
                    agent_id=home.agent.id,
                    source_key="visits",
                ),
                artifact_id=home.widget.id,
                source=source,
                option="week",
                refresh_minutes=60,
            )

    views = [asyncio.create_task(view(user)) for user in viewers]
    async with asyncio.timeout(10):
        for _ in viewers:
            await waiting.acquire()
        await provider.asked.wait()
    # The person who started the read leaves, and the others still get it.
    first = next(
        task
        for task, user in zip(views, viewers, strict=True)
        if user.id == provider.requests[0]["person"]
    )
    first.cancel()
    provider.gate.set()
    results = await asyncio.gather(*views, return_exceptions=True)

    answers = [item for item in results if not isinstance(item, BaseException)]
    assert len(answers) == 2
    assert all(item.data["visits"] == 10 for item in answers)
    assert len(provider.requests) == 1
