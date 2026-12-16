# apps/api/tests/routes/agents/test_agent_routes.py

"""HTTP-boundary tests for workspace agent configuration routes."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.auth.sessions import session_manager
from models.agent import Agent
from models.audit_event import AuditEvent
from models.user import User
from models.workspace import Workspace, WorkspaceRole
from services.audit_events import AuditAction, AuditResourceType
from tests.factories import build_user, build_workspace, build_workspace_membership
from tests.support.auth import bearer_headers

pytestmark = pytest.mark.asyncio

GMAIL_TARGET = {"type": "personal_provider", "provider_key": "gmail"}


async def _authenticated_workspace(
    db: AsyncSession,
    *,
    role: WorkspaceRole = WorkspaceRole.OWNER,
) -> tuple[User, Workspace, dict[str, str]]:
    user = build_user(email=f"agent-{uuid4().hex}@example.com")
    workspace = build_workspace(slug=f"agents-{uuid4().hex[:8]}")
    membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=user.id,
        role=role,
    )
    db.add_all([user, workspace, membership])
    await db.flush()
    user.default_workspace_id = workspace.id
    session = await session_manager.create_session(db, str(user.id))
    await db.commit()
    return user, workspace, bearer_headers(session["session_token"])


async def test_create_agent_route_persists_public_model_shape(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
) -> None:
    user, workspace, headers = await _authenticated_workspace(db_session)
    delegate = Agent(
        name="Delegate Agent",
        slug=f"delegate-{uuid4().hex[:8]}",
        instructions="Delegate.",
        workspace_id=workspace.id,
        created_by=user.id,
        model_provider="openai",
        model="gpt-6-luna",
    )
    db_session.add(delegate)
    await db_session.commit()

    response = await db_async_client.post(
        "/api/v1/agents/",
        headers=headers,
        json={
            "name": " Research Agent ",
            "description": " Plans research ",
            "instructions": " Answer carefully. ",
            "tool_names": [
                "web_search",
                "write_todos",
                "read_todos",
                "google_ads_get_report_field",
                "google_ads_list_report_fields",
            ],
            "tool_policies": {
                "web_search": "auto",
                "write_todos": "approval",
                "google_ads_get_report_field": "approval",
                "google_ads_list_report_fields": "approval",
            },
            "allowed_agent_ids": [str(delegate.id)],
            "model_provider": "OPENAI",
            "model": "gpt-6-luna",
            "model_settings": {"temperature": 0.2, "thinking": "high"},
            "max_steps": 12,
            "is_favorite": True,
            "metadata": {"accent": "green"},
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Research Agent"
    assert body["slug"] == "research-agent"
    assert body["workspace_id"] == str(workspace.id)
    assert body["created_by"] == str(user.id)
    assert body["tool_names"] == ["web_search"]
    assert body["tool_policies"] == {"web_search": "auto"}
    assert body["allowed_agent_ids"] == [str(delegate.id)]
    assert body["model_provider"] == "openai"
    assert body["model"] == "gpt-6-luna"
    assert body["model_settings"] == {"temperature": 0.2, "thinking": "high"}
    assert body["metadata"] == {"accent": "green"}

    fetch_response = await db_async_client.get(
        f"/api/v1/agents/{body['id']}",
        headers=headers,
    )
    assert fetch_response.status_code == 200
    assert fetch_response.json()["metadata"] == {"accent": "green"}

    audit_event = await db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.action == AuditAction.CREATE.value,
            AuditEvent.resource_type == AuditResourceType.AGENT.value,
            AuditEvent.resource_id == body["id"],
        )
    )
    assert audit_event is not None
    assert audit_event.details["slug"] == "research-agent"


async def test_update_and_delete_agent_routes_apply_workspace_write_access(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
) -> None:
    user, workspace, headers = await _authenticated_workspace(db_session)
    agent = Agent(
        name="Draft Agent",
        slug=f"draft-{uuid4().hex[:8]}",
        instructions="Draft.",
        workspace_id=workspace.id,
        created_by=user.id,
        tool_names=["web_search", "write_todos"],
        tool_policies={"web_search": "auto", "write_todos": "approval"},
        model_provider="openai",
        model="gpt-6-luna",
    )
    db_session.add(agent)
    await db_session.commit()

    update_response = await db_async_client.patch(
        f"/api/v1/agents/{agent.id}",
        headers=headers,
        json={
            "name": "Production Agent",
            "tool_names": [
                "web_search",
                "read_todos",
                "google_ads_get_report_field",
                "google_ads_list_report_fields",
            ],
            "tool_policies": {
                "web_search": "auto",
                "google_ads_get_report_field": "approval",
                "google_ads_list_report_fields": "approval",
            },
            "is_active": False,
            "metadata": {"stage": "prod"},
        },
    )

    assert update_response.status_code == 200
    update_body = update_response.json()
    assert update_body["name"] == "Production Agent"
    assert update_body["tool_names"] == ["web_search"]
    assert update_body["tool_policies"] == {"web_search": "auto"}
    assert update_body["is_active"] is False
    assert update_body["metadata"] == {"stage": "prod"}

    delete_response = await db_async_client.delete(
        f"/api/v1/agents/{agent.id}",
        headers=headers,
    )

    assert delete_response.status_code == 204
    await db_session.refresh(agent)
    assert agent.deleted is True
    assert agent.deleted_by == user.id

    fetch_deleted_response = await db_async_client.get(
        f"/api/v1/agents/{agent.id}",
        headers=headers,
    )
    assert fetch_deleted_response.status_code == 404


async def test_all_tools_agent_reports_resolved_tools_and_switches_back_to_explicit(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
) -> None:
    _user, _workspace, headers = await _authenticated_workspace(db_session)

    create_response = await db_async_client.post(
        "/api/v1/agents/",
        headers=headers,
        json={
            "name": "Broad Agent",
            "instructions": "Help.",
            "all_tools": True,
            "excluded_tool_names": ["fetch_url"],
            "tool_policies": {"web_search": "approval"},
        },
    )

    assert create_response.status_code == 201
    created = create_response.json()
    assert created["all_tools"] is True
    assert created["excluded_tool_names"] == ["fetch_url"]
    assert "web_search" in created["tool_names"]
    assert "fetch_url" not in created["tool_names"]

    update_response = await db_async_client.patch(
        f"/api/v1/agents/{created['id']}",
        headers=headers,
        json={"all_tools": False, "tool_names": ["web_search"]},
    )

    assert update_response.status_code == 200
    updated = update_response.json()
    assert updated["all_tools"] is False
    assert updated["excluded_tool_names"] == []
    assert updated["tool_names"] == ["web_search"]
    assert updated["tool_policies"] == {"web_search": "approval"}


async def test_read_only_members_cannot_create_agents(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
) -> None:
    _user, _workspace, headers = await _authenticated_workspace(
        db_session,
        role=WorkspaceRole.READ_ONLY,
    )

    response = await db_async_client.post(
        "/api/v1/agents/",
        headers=headers,
        json={"name": "Blocked", "instructions": "No writes."},
    )

    assert response.status_code == 403
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["detail"] == "Requires workspace write access"


async def _builtin_agent(db: AsyncSession, *, user: User, workspace: Workspace) -> Agent:
    agent = Agent(
        slug="workspace-agent",
        instructions="",
        workspace_id=workspace.id,
        created_by=user.id,
        is_builtin=True,
        all_tools=True,
    )
    db.add(agent)
    await db.commit()
    return agent


async def test_builtin_agent_allows_manager_settings_and_rejects_locked_changes(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
) -> None:
    user, workspace, headers = await _authenticated_workspace(db_session, role=WorkspaceRole.ADMIN)
    agent = await _builtin_agent(db_session, user=user, workspace=workspace)

    locked = await db_async_client.patch(
        f"/api/v1/agents/{agent.id}", headers=headers, json={"name": "Renamed"}
    )
    assert locked.status_code == 400
    assert locked.json()["field"] == "name"

    updated = await db_async_client.patch(
        f"/api/v1/agents/{agent.id}",
        headers=headers,
        json={
            "instructions": "Reply in French.",
            "tool_policies": {"web_search": "approval"},
            "is_active": False,
        },
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["instructions"] == "Reply in French."
    assert body["base_instructions"]
    assert body["tool_policies"] == {"web_search": "approval"}

    cleared = await db_async_client.patch(
        f"/api/v1/agents/{agent.id}", headers=headers, json={"instructions": ""}
    )
    assert cleared.status_code == 200

    deleted = await db_async_client.delete(f"/api/v1/agents/{agent.id}", headers=headers)
    assert deleted.status_code == 400
    await db_session.refresh(agent)
    assert agent.deleted is False


async def test_members_can_only_favorite_the_builtin_agent(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
) -> None:
    user, workspace, headers = await _authenticated_workspace(db_session, role=WorkspaceRole.MEMBER)
    agent = await _builtin_agent(db_session, user=user, workspace=workspace)
    db_session.add(
        Agent(
            name="Favourite",
            slug="favourite",
            instructions="Help.",
            workspace_id=workspace.id,
            created_by=user.id,
            is_favorite=True,
            last_used_at=datetime.now(UTC),
        )
    )
    await db_session.commit()

    # The first listed agent is the composer default.
    listed = await db_async_client.get("/api/v1/agents/", headers=headers)
    assert listed.json()["agents"][0]["id"] == str(agent.id)

    denied = await db_async_client.patch(
        f"/api/v1/agents/{agent.id}", headers=headers, json={"instructions": "Be brief."}
    )
    denied_default = await db_async_client.patch(
        f"/api/v1/agents/{agent.id}",
        headers=headers,
        json={"default_active_context": {"targets": [GMAIL_TARGET]}},
    )
    favorited = await db_async_client.patch(
        f"/api/v1/agents/{agent.id}", headers=headers, json={"is_favorite": True}
    )

    assert denied.status_code == 403
    assert denied_default.status_code == 403
    assert favorited.status_code == 200
    await db_session.refresh(agent)
    assert (agent.instructions, agent.is_favorite) == ("", True)


async def test_a_stale_default_context_blocks_only_changes_to_itself(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
) -> None:
    user, workspace, headers = await _authenticated_workspace(db_session, role=WorkspaceRole.MEMBER)
    removed = {"type": "resource", "integration_resource_id": str(uuid4())}
    agent = Agent(
        name="Client Agent",
        slug="client-agent",
        instructions="Help the client.",
        workspace_id=workspace.id,
        created_by=user.id,
        default_active_context={"targets": [removed]},
    )
    db_session.add(agent)
    await db_session.commit()

    async def save(targets: list[dict[str, str]], **fields: str):
        return await db_async_client.patch(
            f"/api/v1/agents/{agent.id}",
            headers=headers,
            json={"default_active_context": {"targets": targets}, **fields},
        )

    renamed = await save([removed], name="Renamed")
    still_stale = await save([removed, GMAIL_TARGET])
    replaced = await save([GMAIL_TARGET])
    default = await db_async_client.get(
        f"/api/v1/integrations/context/default?agent_id={agent.id}", headers=headers
    )
    cleared = await save([])

    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Renamed"
    assert still_stale.status_code == 400
    assert still_stale.json()["field"] == "default_active_context"
    assert replaced.json()["default_active_context"] == {"targets": [GMAIL_TARGET]}
    assert default.json()["source"] == "agent"
    assert default.json()["missing_provider_keys"] == ["gmail"]
    assert cleared.json()["default_active_context"] is None
    changes = [
        event.details["default_active_context"]
        for event in await db_session.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.resource_id == str(agent.id),
                AuditEvent.action == AuditAction.UPDATE.value,
            )
            .order_by(AuditEvent.created_at)
        )
        if "default_active_context" in event.details
    ]
    assert changes == [
        {"previous": [removed], "value": [GMAIL_TARGET]},
        {"previous": [GMAIL_TARGET], "value": []},
    ]


async def test_default_context_refuses_another_workspaces_agent(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
) -> None:
    _user, _workspace, headers = await _authenticated_workspace(db_session)
    other_user, other_workspace, _headers = await _authenticated_workspace(db_session)
    agent = await _builtin_agent(db_session, user=other_user, workspace=other_workspace)

    response = await db_async_client.get(
        f"/api/v1/integrations/context/default?agent_id={agent.id}", headers=headers
    )

    assert response.status_code == 404


async def test_agent_search_matches_names_and_descriptions_literally(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
) -> None:
    user, workspace, headers = await _authenticated_workspace(db_session)
    for name, description in (
        ("Invoice Chaser", None),
        ("Helper", "Chases 100% of late invoices."),
        ("Writer", "Drafts 100 posts."),
    ):
        db_session.add(
            Agent(
                name=name,
                slug=f"agent-{uuid4().hex[:8]}",
                description=description,
                instructions="Help.",
                workspace_id=workspace.id,
                created_by=user.id,
            )
        )
    await db_session.commit()

    invoices = await db_async_client.get(
        "/api/v1/agents/", headers=headers, params={"search": "invoice"}
    )
    percent = await db_async_client.get(
        "/api/v1/agents/", headers=headers, params={"search": "100%"}
    )

    assert {agent["name"] for agent in invoices.json()["agents"]} == {"Invoice Chaser", "Helper"}
    assert invoices.json()["total"] == 2
    assert [agent["name"] for agent in percent.json()["agents"]] == ["Helper"]
