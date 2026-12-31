# apps/api/tests/support/auth.py
"""Auth-specific helpers for API tests."""

from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from core.auth.sessions import session_manager
from core.settings import settings
from models.workspace import Workspace, WorkspaceRole
from tests.factories import build_user, build_workspace_membership

requires_email_auth = pytest.mark.skipif(
    not settings.EMAIL_AUTH_ENABLED,
    reason="email/password authentication is disabled",
)


def bearer_headers(token: str) -> dict[str, str]:
    """Build Authorization headers for bearer-token tests."""
    return {"Authorization": f"Bearer {token}"}


async def member_headers(
    db: AsyncSession, workspace: Workspace, role: WorkspaceRole
) -> dict[str, str]:
    """Adds a new person to the workspace with this role, signed in. Commits."""
    person = build_user(email=f"{role.value}-{uuid4().hex}@example.com")
    db.add(person)
    await db.flush()
    db.add(build_workspace_membership(workspace_id=workspace.id, user_id=person.id, role=role))
    session = await session_manager.create_session(db, str(person.id))
    await db.commit()
    return {**bearer_headers(session["session_token"]), "X-Workspace": workspace.slug}
