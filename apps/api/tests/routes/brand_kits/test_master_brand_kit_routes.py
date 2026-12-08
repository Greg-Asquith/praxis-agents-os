# apps/api/tests/routes/brand_kits/test_master_brand_kit_routes.py

"""Only super admins write the master kit; every workspace reads it once confirmed."""

from uuid import uuid4

import pytest
from httpx2 import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from core.auth.sessions import session_manager
from core.settings import settings
from models.workspace import WorkspaceRole
from tests.factories import build_user, build_workspace, build_workspace_membership
from tests.support.auth import bearer_headers

pytestmark = pytest.mark.asyncio

URL = "/api/v1/brand-kits/"
MASTER = {
    "name": "Praxis",
    "status": "draft",
    "colours": [{"name": "Ink", "hex": "#101820", "role": "text"}],
}


async def _owner_headers(db: AsyncSession, email: str) -> dict[str, str]:
    user = build_user(email=email)
    workspace = build_workspace(slug=f"brand-route-{uuid4().hex[:8]}")
    db.add_all([user, workspace])
    await db.flush()
    db.add(
        build_workspace_membership(
            workspace_id=workspace.id, user_id=user.id, role=WorkspaceRole.OWNER
        )
    )
    user.default_workspace_id = workspace.id
    session = await session_manager.create_session(db, str(user.id))
    await db.commit()
    return bearer_headers(session["session_token"])


async def test_only_a_super_admin_writes_the_master_kit_and_owners_see_it_once_confirmed(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin_email = f"brand-admin-{uuid4().hex}@example.com"
    monkeypatch.setattr(settings, "SUPER_ADMIN_EMAILS", admin_email)
    admin = await _owner_headers(db_session, admin_email)
    owner = await _owner_headers(db_session, f"brand-owner-{uuid4().hex}@example.com")

    denied = await db_async_client.put(f"{URL}platform", headers=owner, json=MASTER)
    assert denied.status_code == 403

    draft = await db_async_client.put(f"{URL}platform", headers=admin, json=MASTER)
    assert draft.status_code == 200
    assert (await db_async_client.get(URL, headers=owner)).json()["master"] is None

    confirmed = {**MASTER, "status": "confirmed"}
    assert (
        await db_async_client.put(f"{URL}platform", headers=admin, json=confirmed)
    ).status_code == 200
    master = (await db_async_client.get(URL, headers=owner)).json()["master"]
    assert (master["id"], master["can_edit"]) == (draft.json()["id"], False)

    # Workspace routes never reach the master kit.
    renamed = await db_async_client.patch(
        f"{URL}{master['id']}", headers=owner, json={"name": "Renamed"}
    )
    assert renamed.status_code == 404
