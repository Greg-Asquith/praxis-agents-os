# apps/api/tests/routes/artifacts/test_artifact_data_routes.py

"""An HTML Artifact reads a connected account for the person who has it open."""

from uuid import uuid4

import pytest
from httpx2 import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from core.auth.sessions import session_manager
from core.database import maintenance_async_db_session
from models.agent import Agent
from models.artifacts import Artifact
from models.workspace import Workspace
from tests.factories import (
    build_artifact,
    build_artifact_revision,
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


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> FakeProvider:
    return install_fake_provider(monkeypatch)


async def _build(db: AsyncSession, *, shared: bool = True) -> tuple[Workspace, Artifact, dict]:
    """One workspace with an Artifact that reads an account, and a member who didn't connect it."""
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
        tool_names=[READ_TOOL],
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
    revision = build_artifact_revision(
        artifact=artifact, created_by_agent_id=agent.id, live_settings={"sources": [source]}
    )
    db.add(revision)
    await db.flush()
    artifact.current_version_id = revision.id
    session = await session_manager.create_session(db, str(viewer.id))
    await db.commit()
    headers = {**bearer_headers(session["session_token"]), "X-Workspace": workspace.slug}
    return workspace, artifact, headers


async def _read(client: AsyncClient, artifact: Artifact, headers: dict, version_id=None):
    return await client.post(
        f"/api/v1/artifacts/{artifact.id}/data",
        headers=headers,
        json={"version_id": str(version_id or artifact.current_version_id), "key": "visits"},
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
