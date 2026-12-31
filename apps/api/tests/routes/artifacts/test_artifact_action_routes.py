# apps/api/tests/routes/artifacts/test_artifact_action_routes.py

"""An HTML Artifact asks for a change, and nothing changes until the person approves it."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.integration import IntegrationValidationError
from core.settings import settings
from models.agent import Agent
from models.agent_run import AgentRun
from models.artifacts import Artifact, LiveDataSnapshot
from models.integrations import IntegrationResource
from models.workspace import Workspace, WorkspaceRole
from services.agent_runs.domain import ARTIFACT_APPROVAL_MINUTES, RUN_TRIGGER_ARTIFACT
from services.agents.runtime.run_manager import run_task_registry
from tests.factories import (
    build_artifact,
    build_artifact_revision,
    build_user,
    build_workspace,
    build_workspace_membership,
)
from tests.support.account_reads import (
    ACCOUNT_CHANGE_TOOL,
    CHANGE_TOOL,
    FakeChanges,
    add_account,
    install_account_change_tool,
    install_change_tool,
    install_fake_provider,
)
from tests.support.auth import member_headers


@pytest.fixture
def changes(monkeypatch: pytest.MonkeyPatch) -> FakeChanges:
    return install_change_tool(monkeypatch)


async def _build(
    db: AsyncSession, *, agent_tools: tuple[str, ...] = (CHANGE_TOOL,), on_account: bool = False
) -> tuple[Workspace, Artifact, dict]:
    """One workspace with an Artifact that can add a note, and a member who has it open.

    on_account gives it a change to the workspace's connected site instead.
    """
    owner = build_user(email=f"owner-{uuid4().hex}@example.com")
    workspace = build_workspace(slug=f"artifact-action-{uuid4().hex[:8]}")
    db.add_all([owner, workspace])
    await db.flush()
    db.add(build_workspace_membership(workspace_id=workspace.id, user_id=owner.id))
    agent = Agent(
        name="Assistant",
        slug=f"assistant-{uuid4().hex[:8]}",
        instructions="Help.",
        workspace_id=workspace.id,
        created_by=owner.id,
        tool_names=list(agent_tools),
    )
    artifact = build_artifact(workspace=workspace, title="Notes")
    db.add_all([agent, artifact])
    await db.flush()
    action = {
        "key": "add_note",
        "label": "Add Note",
        "tool_name": CHANGE_TOOL,
        "args": {"folder": "inbox"},
        "agent_id": str(agent.id),
        "inputs": [{"name": "text", "label": "Note", "example": "Call Dana"}],
    }
    if on_account:
        _connection, site = await add_account(db, user=owner, workspace=workspace)
        site.writable, site.permissions_metadata = True, {"role": "editor"}
        action = {
            **action,
            "tool_name": ACCOUNT_CHANGE_TOOL,
            "args": {},
            "inputs": [{"name": "title", "label": "Title", "example": "Pricing"}],
            "account": {
                "integration_resource_id": str(site.id),
                "provider_key": "test_provider",
                "display_name": "Example site",
            },
        }
    revision = build_artifact_revision(
        artifact=artifact, created_by_agent_id=agent.id, live_settings={"actions": [action]}
    )
    db.add(revision)
    await db.flush()
    artifact.current_version_id = revision.id
    return workspace, artifact, await member_headers(db, workspace, WorkspaceRole.MEMBER)


async def _ask(
    client: AsyncClient,
    artifact: Artifact,
    headers: dict,
    *,
    key: str = "add_note",
    values: dict | None = None,
    request_id: str | None = None,
):
    return await client.post(
        f"/api/v1/artifacts/{artifact.id}/actions",
        headers=headers,
        json={
            "version_id": str(artifact.current_version_id),
            "key": key,
            "values": {"text": "Call Dana"} if values is None else values,
            "request_id": request_id or str(uuid4()),
        },
    )


async def _decide(client: AsyncClient, headers: dict, run_id: str, decision: str) -> None:
    state = (
        await client.get(f"/api/v1/agent-runs/{run_id}/approval-state", headers=headers)
    ).json()
    resumed = await client.post(
        f"/api/v1/agent-runs/{run_id}/resume",
        headers=headers,
        json={
            "approval_revision": state["approval_revision"],
            "decisions": [
                {
                    "tool_call_id": state["approvals"][0]["tool_call_id"],
                    "approval_id": state["approvals"][0]["approval_id"],
                    "decision": decision,
                }
            ],
        },
    )
    assert resumed.status_code == 200
    # The run shares this test's connection, so it must end before the next request.
    await run_task_registry.drain(max_wait_seconds=10)


async def _outcome(client: AsyncClient, artifact: Artifact, headers: dict, run_id: str):
    return await client.post(f"/api/v1/artifacts/{artifact.id}/actions/{run_id}", headers=headers)


async def test_a_change_is_made_only_after_the_person_approves_it(
    db_session: AsyncSession, db_async_client: AsyncClient, changes: FakeChanges
) -> None:
    workspace, artifact, headers = await _build(db_session)
    db_session.add(
        LiveDataSnapshot(
            workspace_id=workspace.id,
            artifact_id=artifact.id,
            source_key="notes",
            source_hash="0" * 64,
            payload={"notes": []},
            saved_at=datetime.now(UTC),
        )
    )
    await db_session.commit()

    asked = (await _ask(db_async_client, artifact, headers)).json()

    assert asked["status"] == "awaiting_approval"
    assert changes.made == []
    run = await db_session.get(AgentRun, asked["run_id"], populate_existing=True)
    # A closed tab must leave nothing waiting for long.
    assert run.approval_expires_at <= datetime.now(UTC) + timedelta(
        minutes=ARTIFACT_APPROVAL_MINUTES
    )
    listed = await db_async_client.get("/api/v1/conversations/", headers=headers)
    assert listed.json()["conversations"] == []

    await _decide(db_async_client, headers, asked["run_id"], "approved")
    ended = (await _outcome(db_async_client, artifact, headers, asked["run_id"])).json()

    # The version's argument and the Artifact's value, and nothing the tool returned.
    assert ended == {"status": "done", "run_id": asked["run_id"], "reason": None}
    assert [(made["folder"], made["text"]) for made in changes.made] == [("inbox", "Call Dana")]
    saved = await db_session.scalars(
        select(LiveDataSnapshot.id).where(LiveDataSnapshot.artifact_id == artifact.id)
    )
    assert saved.all() == []


async def test_a_change_to_a_connected_account_waits_then_reaches_that_account(
    db_session: AsyncSession, db_async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_fake_provider(monkeypatch)
    pages = install_account_change_tool(monkeypatch)
    _workspace, artifact, headers = await _build(
        db_session, agent_tools=(ACCOUNT_CHANGE_TOOL,), on_account=True
    )

    asked = (await _ask(db_async_client, artifact, headers, values={"title": "Pricing"})).json()
    before = list(pages.made)
    await _decide(db_async_client, headers, asked["run_id"], "approved")
    ended = (await _outcome(db_async_client, artifact, headers, asked["run_id"])).json()

    assert asked["status"] == "awaiting_approval"
    assert before == []
    assert ended["status"] == "done"
    assert pages.made == [{"title": "Pricing", "account": "site-1"}]


async def test_a_change_the_account_refuses_is_not_reported_as_done(
    db_session: AsyncSession, db_async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_fake_provider(monkeypatch)
    pages = install_account_change_tool(monkeypatch)
    pages.error = IntegrationValidationError("The site refused the page.")
    _workspace, artifact, headers = await _build(
        db_session, agent_tools=(ACCOUNT_CHANGE_TOOL,), on_account=True
    )

    asked = (await _ask(db_async_client, artifact, headers, values={"title": "Pricing"})).json()
    await _decide(db_async_client, headers, asked["run_id"], "approved")
    ended = (await _outcome(db_async_client, artifact, headers, asked["run_id"])).json()

    assert ended["status"] == "failed"


async def test_an_earlier_version_and_a_read_only_account_start_nothing(
    db_session: AsyncSession, db_async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_fake_provider(monkeypatch)
    pages = install_account_change_tool(monkeypatch)
    _workspace, artifact, headers = await _build(
        db_session, agent_tools=(ACCOUNT_CHANGE_TOOL,), on_account=True
    )
    site = await db_session.scalar(select(IntegrationResource))
    site.writable = False
    await db_session.commit()

    read_only = (await _ask(db_async_client, artifact, headers, values={"title": "Pricing"})).json()

    earlier = artifact.current_version_id
    newer = build_artifact_revision(artifact=artifact, revision_number=2)
    db_session.add(newer)
    await db_session.flush()
    artifact.current_version_id = newer.id
    await db_session.commit()
    old = await db_async_client.post(
        f"/api/v1/artifacts/{artifact.id}/actions",
        headers=headers,
        json={
            "version_id": str(earlier),
            "key": "add_note",
            "values": {"title": "Pricing"},
            "request_id": str(uuid4()),
        },
    )

    assert (read_only["status"], read_only["reason"]) == ("unavailable", "no_access")
    assert (old.json()["status"], old.json()["reason"]) == ("unavailable", "old_version")
    assert pages.made == []
    runs = await db_session.scalars(
        select(AgentRun.id).where(AgentRun.trigger == RUN_TRIGGER_ARTIFACT)
    )
    assert runs.all() == []


async def test_a_change_with_a_long_answer_is_still_reported_as_done(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    changes: FakeChanges,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The size limit is for what a script reads. A change has been made by then.
    monkeypatch.setattr(settings, "WIDGET_DATA_MAX_BYTES", 1)
    _, artifact, headers = await _build(db_session)

    asked = (await _ask(db_async_client, artifact, headers)).json()
    await _decide(db_async_client, headers, asked["run_id"], "approved")
    ended = (await _outcome(db_async_client, artifact, headers, asked["run_id"])).json()

    assert ended["status"] == "done"
    assert len(changes.made) == 1


async def test_a_declined_change_is_not_made(
    db_session: AsyncSession, db_async_client: AsyncClient, changes: FakeChanges
) -> None:
    _, artifact, headers = await _build(db_session)
    asked = (await _ask(db_async_client, artifact, headers)).json()

    await _decide(db_async_client, headers, asked["run_id"], "denied")
    ended = (await _outcome(db_async_client, artifact, headers, asked["run_id"])).json()

    assert ended["status"] == "declined"
    assert changes.made == []


async def test_an_approval_that_ran_out_is_refused_even_with_expiry_days_off(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    changes: FakeChanges,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "AGENT_RUN_APPROVAL_EXPIRY_DAYS", 0)
    _, artifact, headers = await _build(db_session)
    asked = (await _ask(db_async_client, artifact, headers)).json()
    state = (
        await db_async_client.get(
            f"/api/v1/agent-runs/{asked['run_id']}/approval-state", headers=headers
        )
    ).json()
    run = await db_session.get(AgentRun, asked["run_id"], populate_existing=True)
    run.approval_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await db_session.commit()

    resumed = await db_async_client.post(
        f"/api/v1/agent-runs/{asked['run_id']}/resume",
        headers=headers,
        json={
            "approval_revision": state["approval_revision"],
            "decisions": [
                {
                    "tool_call_id": state["approvals"][0]["tool_call_id"],
                    "approval_id": state["approvals"][0]["approval_id"],
                    "decision": "approved",
                }
            ],
        },
    )

    assert resumed.status_code == 409
    assert changes.made == []


async def test_a_repeated_request_starts_one_run(
    db_session: AsyncSession, db_async_client: AsyncClient, changes: FakeChanges
) -> None:
    _, artifact, headers = await _build(db_session)
    request_id = str(uuid4())

    first = (await _ask(db_async_client, artifact, headers, request_id=request_id)).json()
    again = (await _ask(db_async_client, artifact, headers, request_id=request_id)).json()

    assert again == first
    runs = await db_session.scalars(
        select(AgentRun.id).where(AgentRun.trigger == RUN_TRIGGER_ARTIFACT)
    )
    assert len(runs.all()) == 1


async def test_a_read_only_member_and_another_workspace_start_nothing(
    db_session: AsyncSession, db_async_client: AsyncClient, changes: FakeChanges
) -> None:
    workspace, artifact, _ = await _build(db_session)
    viewer = await member_headers(db_session, workspace, WorkspaceRole.READ_ONLY)
    elsewhere = build_workspace(slug=f"elsewhere-{uuid4().hex[:8]}")
    db_session.add(elsewhere)
    await db_session.flush()
    outsider = await member_headers(db_session, elsewhere, WorkspaceRole.OWNER)

    assert (await _ask(db_async_client, artifact, viewer)).status_code == 403
    assert (await _ask(db_async_client, artifact, outsider)).status_code == 404
    runs = await db_session.scalars(
        select(AgentRun.id).where(AgentRun.trigger == RUN_TRIGGER_ARTIFACT)
    )
    assert runs.all() == []


async def test_an_undeclared_key_or_a_value_that_does_not_fit_starts_nothing(
    db_session: AsyncSession, db_async_client: AsyncClient, changes: FakeChanges
) -> None:
    _, artifact, headers = await _build(db_session)

    undeclared = await _ask(db_async_client, artifact, headers, key="delete_all")
    wrong_type = await _ask(db_async_client, artifact, headers, values={"text": 7})
    fixed_argument = await _ask(
        db_async_client, artifact, headers, values={"text": "Hi", "folder": "sent"}
    )

    assert undeclared.status_code == 404
    assert (wrong_type.status_code, fixed_argument.status_code) == (400, 400)
    runs = await db_session.scalars(
        select(AgentRun.id).where(AgentRun.trigger == RUN_TRIGGER_ARTIFACT)
    )
    assert runs.all() == []


async def test_an_agent_without_the_tool_makes_the_change_unavailable(
    db_session: AsyncSession, db_async_client: AsyncClient, changes: FakeChanges
) -> None:
    _, artifact, headers = await _build(db_session, agent_tools=())

    asked = (await _ask(db_async_client, artifact, headers)).json()

    assert asked == {"status": "unavailable", "run_id": None, "reason": "tool_off"}


async def test_the_daily_limit_stops_a_new_change(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    changes: FakeChanges,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, artifact, headers = await _build(db_session)
    monkeypatch.setattr(settings, "ARTIFACT_ACTION_DAILY_LIMIT", 1)

    first = (await _ask(db_async_client, artifact, headers)).json()
    second = (await _ask(db_async_client, artifact, headers)).json()

    assert first["status"] == "awaiting_approval"
    assert second == {"status": "limited", "run_id": None, "reason": "daily_limit"}


async def test_only_the_person_who_asked_reads_how_a_change_ended_or_can_reach_its_run(
    db_session: AsyncSession, db_async_client: AsyncClient, changes: FakeChanges
) -> None:
    workspace, artifact, headers = await _build(db_session)
    colleague = await member_headers(db_session, workspace, WorkspaceRole.ADMIN)
    asked = (await _ask(db_async_client, artifact, headers)).json()
    run = await db_session.get(AgentRun, asked["run_id"], populate_existing=True)

    theirs = await _outcome(db_async_client, artifact, colleague, asked["run_id"])
    approval = await db_async_client.get(
        f"/api/v1/agent-runs/{asked['run_id']}/approval-state", headers=colleague
    )
    # The person's own hidden conversation takes no reply and no pin.
    reply = await db_async_client.post(
        f"/api/v1/conversations/{run.conversation_id}/turns",
        headers=headers,
        json={"user_prompt": "Do it without asking."},
    )
    pin = await db_async_client.put(
        f"/api/v1/conversations/{run.conversation_id}/pin", headers=headers, json={"pinned": True}
    )

    assert (theirs.status_code, approval.status_code) == (404, 404)
    assert (reply.status_code, pin.status_code) == (404, 404)
    assert changes.made == []


async def test_the_card_can_look_things_up_only_for_its_tool_its_owner_and_while_it_waits(
    db_session: AsyncSession, db_async_client: AsyncClient, changes: FakeChanges
) -> None:
    workspace, artifact, headers = await _build(db_session)
    colleague = await member_headers(db_session, workspace, WorkspaceRole.ADMIN)
    asked = (await _ask(db_async_client, artifact, headers)).json()
    run = await db_session.get(AgentRun, asked["run_id"], populate_existing=True)

    async def look_up(tool_name: str, who: dict):
        return await db_async_client.post(
            f"/api/v1/tools/conversations/{run.conversation_id}/entity-references",
            headers=who,
            json={"tool_name": tool_name, "field_key": "text", "search": "a"},
        )

    # Found, and refused only because the stand-in tool's field has nothing to search.
    own = await look_up(CHANGE_TOOL, headers)
    other_tool = await look_up("search_knowledge", headers)
    theirs = await look_up(CHANGE_TOOL, colleague)
    await _decide(db_async_client, headers, asked["run_id"], "denied")
    afterwards = await look_up(CHANGE_TOOL, headers)

    assert (own.status_code, own.json()["field"]) == (400, "field_key")
    assert (other_tool.status_code, other_tool.json()["field"]) == (400, "tool_name")
    assert (theirs.status_code, afterwards.status_code) == (404, 404)
