# apps/api/tests/routes/home/test_home_widget_routes.py

"""Each member's Home layout."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.auth.sessions import session_manager
from models.artifacts import Artifact, LiveDataSnapshot
from models.audit_event import AuditEvent
from models.user import User
from models.workspace import Workspace, WorkspaceMembership, WorkspaceRole
from tests.factories import (
    build_artifact,
    build_artifact_revision,
    build_conversation,
    build_user,
    build_workspace,
    build_workspace_membership,
)
from tests.support.auth import bearer_headers

pytestmark = pytest.mark.asyncio

URL = "/api/v1/home/widgets"


async def _member(
    db: AsyncSession,
    *,
    workspace: Workspace | None = None,
    role: WorkspaceRole = WorkspaceRole.MEMBER,
) -> tuple[dict[str, str], User, Workspace, WorkspaceMembership]:
    user = build_user(email=f"home-widget-{uuid4().hex}@example.com")
    if workspace is None:
        workspace = build_workspace(slug=f"home-widget-{uuid4().hex[:8]}")
        db.add(workspace)
    membership = build_workspace_membership(workspace_id=workspace.id, user_id=user.id, role=role)
    db.add_all([user, membership])
    await db.flush()
    session = await session_manager.create_session(db, str(user.id))
    headers = bearer_headers(session["session_token"])
    headers["X-Workspace"] = workspace.slug
    return headers, user, workspace, membership


async def _artifact(
    db: AsyncSession,
    *,
    workspace: Workspace,
    size: str | None = "wide",
    slots: tuple[str, ...] = (),
    **overrides,
) -> Artifact:
    artifact = build_artifact(
        workspace=workspace, **{"artifact_type": "widget", "title": "Launch", **overrides}
    )
    db.add(artifact)
    await db.flush()
    live_settings = {"size": size} if size else None
    if slots:
        live_settings["slots"] = [{"key": key, "description": "Figures"} for key in slots]
    revision = build_artifact_revision(artifact=artifact, live_settings=live_settings)
    db.add(revision)
    await db.flush()
    artifact.current_version_id = revision.id
    await db.flush()
    return artifact


def _layout(*artifacts: Artifact) -> dict[str, list[dict[str, str]]]:
    return {"items": [{"artifact_id": str(item.id), "size": "small"} for item in artifacts]}


def _ids(response) -> list[str]:
    assert response.status_code == 200, response.text
    return [item["artifact_id"] for item in response.json()["items"]]


async def test_layout_refuses_too_many_widgets_other_types_and_other_workspaces(
    db_session: AsyncSession, db_async_client: AsyncClient
) -> None:
    headers, _, workspace, _ = await _member(db_session)
    _, _, other_workspace, _ = await _member(db_session)
    widgets = [await _artifact(db_session, workspace=workspace) for _ in range(13)]
    page = await _artifact(db_session, workspace=workspace, artifact_type="html", size=None)
    foreign = await _artifact(db_session, workspace=other_workspace)
    await db_session.commit()

    saved = await db_async_client.put(URL, headers=headers, json=_layout(*widgets[:12]))
    assert _ids(saved) == [str(item.id) for item in widgets[:12]]
    for refused in (widgets, [page], [foreign], [widgets[0], widgets[0]]):
        response = await db_async_client.put(URL, headers=headers, json=_layout(*refused))
        assert response.status_code == 400
    added = await db_async_client.post(
        URL, headers=headers, json={"artifact_id": str(widgets[12].id)}
    )
    assert added.status_code == 400
    added = await db_async_client.post(URL, headers=headers, json={"artifact_id": str(foreign.id)})
    assert added.status_code == 404
    # A refused change leaves the layout as it was.
    kept = await db_async_client.get(URL, headers=headers)
    assert _ids(kept) == [str(item.id) for item in widgets[:12]]


async def test_a_layout_is_personal_and_hides_a_teammates_conversation(
    db_session: AsyncSession, db_async_client: AsyncClient
) -> None:
    headers, _, workspace, _ = await _member(db_session, role=WorkspaceRole.READ_ONLY)
    teammate_headers, teammate, _, _ = await _member(db_session, workspace=workspace)
    conversation = build_conversation(user=teammate, workspace=workspace)
    db_session.add(conversation)
    await db_session.flush()
    widget = await _artifact(db_session, workspace=workspace, conversation_id=conversation.id)
    await db_session.commit()
    body = {"artifact_id": str(widget.id)}

    await db_async_client.post(URL, headers=headers, json=body)
    again = await db_async_client.post(URL, headers=headers, json=body)

    assert again.json()["items"] == [
        {
            "artifact_id": str(widget.id),
            "title": "Launch",
            "current_version_id": str(widget.current_version_id),
            "size": "wide",
            "refresh_minutes": None,
            "options": {},
            "conversation_id": None,
            "can_edit": False,
            "slots": [],
            "sources": [],
            "prompts": [],
        }
    ]
    assert _ids(await db_async_client.get(URL, headers=teammate_headers)) == []
    theirs = await db_async_client.post(URL, headers=teammate_headers, json=body)
    assert theirs.json()["items"][0]["conversation_id"] == str(conversation.id)
    assert _ids(await db_async_client.delete(f"{URL}/mine", headers=teammate_headers)) == []
    assert _ids(await db_async_client.get(URL, headers=headers)) == [str(widget.id)]


async def test_home_leaves_out_what_is_gone_or_unreadable(
    db_session: AsyncSession, db_async_client: AsyncClient
) -> None:
    headers, _, workspace, membership = await _member(db_session)
    _, _, other_workspace, _ = await _member(db_session)
    kept = await _artifact(db_session, workspace=workspace)
    deleted = await _artifact(db_session, workspace=workspace, deleted=True)
    foreign = await _artifact(db_session, workspace=other_workspace)
    broken = await _artifact(db_session, workspace=workspace, size="enormous")
    membership.home_widgets = [
        {"artifact_id": "not-an-id", "size": "small"},
        *_layout(deleted, foreign, broken, kept)["items"],
    ]
    await db_session.commit()

    assert _ids(await db_async_client.get(URL, headers=headers)) == [str(kept.id)]


async def test_members_start_from_the_default_until_they_change_their_own(
    db_session: AsyncSession, db_async_client: AsyncClient
) -> None:
    admin_headers, admin, workspace, membership = await _member(
        db_session, role=WorkspaceRole.ADMIN
    )
    headers, _, _, _ = await _member(db_session, workspace=workspace)
    arranged_headers, _, _, arranged = await _member(db_session, workspace=workspace)
    first = await _artifact(db_session, workspace=workspace)
    second = await _artifact(db_session, workspace=workspace)
    gone = await _artifact(db_session, workspace=workspace, deleted=True)
    membership.home_widgets = [
        {
            "artifact_id": str(first.id),
            "size": "large",
            "refresh_minutes": 60,
            "options": {"visits": "month"},
        },
        *_layout(gone)["items"],
    ]
    # Someone who removed every widget keeps an empty Home.
    arranged.home_widgets = []
    await db_session.commit()

    saved = await db_async_client.put(f"{URL}/default", headers=admin_headers)
    assert _ids(saved) == [str(first.id)]
    await db_session.refresh(workspace)
    # The admin's choice on a switch and a deleted widget stay behind.
    default = [{"artifact_id": str(first.id), "size": "large", "refresh_minutes": 60}]
    assert workspace.default_home_widgets == default
    event = await db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.workspace_id == workspace.id, AuditEvent.resource_type == "workspace"
        )
    )
    assert event is not None
    assert event.actor_id == str(admin.id)
    assert event.details["default_home_widgets"] == {"previous": [], "value": default}

    followed = await db_async_client.get(URL, headers=headers)
    assert _ids(followed) == [str(first.id)]
    assert followed.json()["source"] == "workspace"
    assert _ids(await db_async_client.get(URL, headers=arranged_headers)) == []

    added = await db_async_client.post(URL, headers=headers, json={"artifact_id": str(second.id)})
    assert _ids(added) == [str(first.id), str(second.id)]
    assert (added.json()["source"], added.json()["has_workspace_default"]) == ("member", True)
    await db_session.refresh(workspace)
    assert workspace.default_home_widgets == default

    reset = await db_async_client.delete(f"{URL}/mine", headers=headers)
    assert (_ids(reset), reset.json()["source"]) == ([str(first.id)], "workspace")


async def test_only_an_owner_or_admin_of_a_shared_workspace_saves_the_default(
    db_session: AsyncSession, db_async_client: AsyncClient
) -> None:
    headers, _, workspace, _ = await _member(db_session)
    owner_headers, _, personal, _ = await _member(db_session, role=WorkspaceRole.OWNER)
    personal.is_personal = True
    widget = await _artifact(db_session, workspace=workspace)
    await db_session.commit()
    await db_async_client.post(URL, headers=headers, json={"artifact_id": str(widget.id)})

    assert (await db_async_client.put(f"{URL}/default", headers=headers)).status_code == 403
    assert (await db_async_client.put(f"{URL}/default", headers=owner_headers)).status_code == 400
    await db_session.refresh(workspace)
    assert workspace.default_home_widgets is None


async def test_any_member_reads_a_declared_slot_and_no_other_workspace_can(
    db_session: AsyncSession, db_async_client: AsyncClient
) -> None:
    headers, _, workspace, _ = await _member(db_session, role=WorkspaceRole.READ_ONLY)
    other_headers, _, _, _ = await _member(db_session)
    widget = await _artifact(db_session, workspace=workspace, slots=("orders", "stock"))
    saved_at = datetime(2026, 3, 2, 9, tzinfo=UTC)
    for key in ("orders", "removed"):
        db_session.add(
            LiveDataSnapshot(
                workspace_id=workspace.id,
                artifact_id=widget.id,
                source_key=key,
                payload={"open": 4},
                saved_at=saved_at,
            )
        )
    await db_session.commit()

    async def read(key: str, headers: dict[str, str]):
        return await db_async_client.post(
            f"{URL}/{widget.id}/data",
            headers=headers,
            json={"version_id": str(widget.current_version_id), "key": key},
        )

    saved = (await read("orders", headers)).json()
    assert saved["data"] == {"open": 4}
    assert datetime.fromisoformat(saved["saved_at"]) == saved_at
    empty = (await read("stock", headers)).json()
    assert (empty["data"], empty["saved_at"], empty["problem"]) == (None, None, None)
    assert (await read("removed", headers)).status_code == 404
    assert (await read("orders", other_headers)).status_code == 404
