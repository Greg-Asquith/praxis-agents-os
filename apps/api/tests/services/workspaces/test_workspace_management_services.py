# apps/api/tests/services/workspaces/test_workspace_management_services.py

"""Focused tests for workspace-management service invariants."""

import asyncio
import importlib
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import pytest_asyncio
from pydantic import SecretStr
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.auth import AuthorizationError
from core.exceptions.general import AppValidationError, ConflictError
from core.settings import settings
from models.agent import Agent
from models.audit_event import AuditEvent
from models.jobs import Job
from models.security import SecurityEvent
from models.user import User, UserAuth
from models.workspace import Workspace, WorkspaceInvitation, WorkspaceMembership, WorkspaceRole
from services.audit_events import AuditAction, AuditResourceType
from services.auth.schemas import CurrentUserUpdateRequest
from services.auth.update_current_user import update_current_user
from services.security import SecurityEventType
from services.storage.domain import PROVISION_WORKSPACE_BUCKET_KIND
from services.workspaces import create_workspace, delete_workspace, update_workspace
from services.workspaces.invitations import (
    accept_invitation_by_id,
    accept_invitation_by_token,
    accept_pending_invitations_for_user,
    create_invitation,
)
from services.workspaces.memberships import create_membership, delete_membership, update_membership
from services.workspaces.provisioning import provision_personal_workspace
from services.workspaces.schemas import (
    WorkspaceCreateRequest,
    WorkspaceInvitationCreateRequest,
    WorkspaceMembershipCreateRequest,
    WorkspaceMembershipUpdateRequest,
    WorkspaceUpdateRequest,
)
from tests.factories import build_user, build_workspace, build_workspace_membership
from tests.support.requests import build_test_request

pytestmark = pytest.mark.asyncio


async def test_create_workspace_generates_unique_slug_and_owner_membership(
    db_session: AsyncSession,
) -> None:
    actor = build_user(email="owner@example.com")
    existing_workspace = build_workspace(slug="agent-team", name="Existing Agent Team")
    db_session.add_all([actor, existing_workspace])
    await db_session.flush()

    result = await create_workspace(
        db_session,
        request=build_test_request(path="/api/v1/workspaces/"),
        actor=actor,
        payload=WorkspaceCreateRequest(name="Agent Team"),
    )

    assert result.slug == "agent-team-2"
    assert result.current_user_role == WorkspaceRole.OWNER

    membership = await db_session.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == result.id,
            WorkspaceMembership.user_id == actor.id,
            WorkspaceMembership.deleted.is_(False),
        )
    )
    assert membership is not None
    assert membership.role == WorkspaceRole.OWNER.value

    audit_event = await db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.action == AuditAction.CREATE.value,
            AuditEvent.resource_type == AuditResourceType.WORKSPACE.value,
            AuditEvent.resource_id == str(result.id),
        )
    )
    assert audit_event is not None
    assert audit_event.details["slug"] == "agent-team-2"
    assert audit_event.details["owner_membership_id"] == str(membership.id)

    job = await db_session.scalar(
        select(Job).where(
            Job.kind == PROVISION_WORKSPACE_BUCKET_KIND,
            Job.workspace_id == result.id,
        )
    )
    assert job is not None
    assert job.initiated_by_user_id == actor.id


async def test_personal_workspace_creation_enqueues_bucket_provisioning(
    db_session: AsyncSession,
) -> None:
    user = build_user(email="personal-storage@example.com")
    db_session.add(user)
    await db_session.flush()

    workspace = await provision_personal_workspace(db_session, user)

    job = await db_session.scalar(
        select(Job).where(
            Job.kind == PROVISION_WORKSPACE_BUCKET_KIND,
            Job.workspace_id == workspace.id,
        )
    )
    assert job is not None
    assert job.subject_type == "workspace"
    assert job.subject_id == workspace.id


@pytest_asyncio.fixture
async def runtime_db(db_session: AsyncSession) -> AsyncIterator[AsyncSession]:
    # Production session class, so the test cannot supply missing tenant context.
    async with AsyncSession(
        bind=db_session.bind, expire_on_commit=False, join_transaction_mode="create_savepoint"
    ) as session:
        yield session


async def _builtin_agent(db: AsyncSession, workspace_id) -> Agent | None:
    return await db.scalar(
        select(Agent).where(Agent.workspace_id == workspace_id, Agent.is_builtin.is_(True))
    )


async def test_team_workspace_builtin_agent_is_provisioned_and_follows_renames(
    runtime_db: AsyncSession,
) -> None:
    actor = build_user(email=f"builtin-team-{uuid4().hex}@example.com")
    runtime_db.add(actor)
    await runtime_db.flush()
    request = build_test_request(path="/api/v1/workspaces/")

    created = await create_workspace(
        runtime_db, request=request, actor=actor, payload=WorkspaceCreateRequest(name="Acme")
    )

    agent = await _builtin_agent(runtime_db, created.id)
    assert agent is not None
    assert (agent.name, agent.slug, agent.all_tools) == ("Acme Agent", "workspace-agent", True)

    await update_workspace(
        runtime_db,
        request=request,
        actor=actor,
        workspace_id=created.id,
        payload=WorkspaceUpdateRequest(name="Globex"),
    )

    await runtime_db.refresh(agent)
    assert agent.name == "Globex Agent"


async def test_personal_builtin_agent_name_follows_owner_first_name(
    runtime_db: AsyncSession,
) -> None:
    user = build_user(email=f"builtin-personal-{uuid4().hex}@example.com")
    user.display_name = "Dana Lee"
    runtime_db.add(user)
    await runtime_db.flush()

    workspace = await provision_personal_workspace(runtime_db, user)

    agent = await _builtin_agent(runtime_db, workspace.id)
    assert agent is not None
    assert agent.name == "Dana's Agent"

    await update_current_user(
        runtime_db,
        request=build_test_request(path="/api/v1/auth/me", method="PATCH"),
        user=user,
        payload=CurrentUserUpdateRequest(display_name="Kai"),
    )

    await runtime_db.refresh(agent)
    assert agent.name == "Kai's Agent"


async def test_delete_workspace_rejects_personal_workspaces(db_session: AsyncSession) -> None:
    actor = build_user(email="owner@example.com")
    workspace = build_workspace(slug="personal-owner", is_personal=True)
    membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=actor.id,
        role=WorkspaceRole.OWNER,
    )
    db_session.add_all([actor, workspace, membership])
    await db_session.flush()

    with pytest.raises(AppValidationError, match="Personal workspaces cannot be deleted"):
        await delete_workspace(
            db_session,
            request=build_test_request(
                path=f"/api/v1/workspaces/{workspace.id}",
                method="DELETE",
            ),
            actor=actor,
            workspace_id=workspace.id,
        )

    assert workspace.deleted is False
    assert membership.deleted is False


async def test_member_cannot_change_the_workspace_default_model(db_session: AsyncSession) -> None:
    actor = build_user(email=f"default-model-member-{uuid4().hex}@example.com")
    workspace = build_workspace(slug=f"default-model-member-{uuid4().hex[:8]}")
    membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=actor.id,
        role=WorkspaceRole.MEMBER,
    )
    db_session.add_all([actor, workspace, membership])
    await db_session.flush()

    with pytest.raises(AuthorizationError):
        await update_workspace(
            db_session,
            request=build_test_request(path=f"/api/v1/workspaces/{workspace.id}", method="PATCH"),
            actor=actor,
            workspace_id=workspace.id,
            payload=WorkspaceUpdateRequest(
                default_model_provider="openai", default_model="gpt-6-luna"
            ),
        )

    assert workspace.default_model_provider is None
    assert workspace.default_model is None


async def test_update_workspace_default_model_rejects_unavailable_models_and_audits(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    actor = build_user(email=f"default-model-{uuid4().hex}@example.com")
    workspace = build_workspace(slug=f"default-model-{uuid4().hex[:8]}")
    membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=actor.id,
        role=WorkspaceRole.ADMIN,
    )
    db_session.add_all([actor, workspace, membership])
    await db_session.flush()
    request = build_test_request(path=f"/api/v1/workspaces/{workspace.id}", method="PATCH")

    with pytest.raises(AppValidationError, match="Choose an available model"):
        await update_workspace(
            db_session,
            request=request,
            actor=actor,
            workspace_id=workspace.id,
            payload=WorkspaceUpdateRequest(default_model_provider="openai", default_model="nope"),
        )

    # A catalogue model whose provider this deployment cannot run is rejected too.
    monkeypatch.setattr(settings, "ANTHROPIC_VERTEX_AI", False)
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", None)
    unavailable = WorkspaceUpdateRequest(
        default_model_provider="anthropic", default_model="claude-sonnet-5"
    )
    with pytest.raises(AppValidationError, match="Choose an available model"):
        await update_workspace(
            db_session, request=request, actor=actor, workspace_id=workspace.id, payload=unavailable
        )
    audit_count = select(func.count()).where(AuditEvent.workspace_id == workspace.id)
    assert await db_session.scalar(audit_count) == 0
    assert workspace.default_model_provider is None

    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", SecretStr("test-key"))
    updated = await update_workspace(
        db_session,
        request=request,
        actor=actor,
        workspace_id=workspace.id,
        payload=WorkspaceUpdateRequest(
            default_model_provider="anthropic", default_model="claude-sonnet-5"
        ),
    )

    assert (updated.default_model_provider, updated.default_model) == (
        "anthropic",
        "claude-sonnet-5",
    )
    event = await db_session.scalar(
        select(AuditEvent).where(AuditEvent.resource_id == str(workspace.id))
    )
    assert event is not None
    assert event.details["default_model"] == {
        "previous": None,
        "value": "anthropic/claude-sonnet-5",
    }


async def test_delete_workspace_soft_deletes_children_and_clears_user_defaults(
    db_session: AsyncSession,
) -> None:
    actor = build_user(email="owner@example.com")
    member = build_user(email="member@example.com")
    workspace = build_workspace(slug="team-workspace", is_personal=False)
    owner_membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=actor.id,
        role=WorkspaceRole.OWNER,
    )
    member_membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=member.id,
        role=WorkspaceRole.MEMBER,
    )
    invitation = WorkspaceInvitation(
        workspace_id=workspace.id,
        email="invited@example.com",
        role=WorkspaceRole.MEMBER.value,
        invited_by=actor.id,
        token_hash=WorkspaceInvitation.hash_raw_token("raw-invite-token"),
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    member.default_workspace_id = workspace.id
    db_session.add_all([actor, member, workspace, owner_membership, member_membership, invitation])
    await db_session.flush()

    await delete_workspace(
        db_session,
        request=build_test_request(
            path=f"/api/v1/workspaces/{workspace.id}",
            method="DELETE",
        ),
        actor=actor,
        workspace_id=workspace.id,
    )
    await db_session.refresh(member)

    assert workspace.deleted is True
    assert owner_membership.deleted is True
    assert member_membership.deleted is True
    assert invitation.deleted is True
    assert member.default_workspace_id is None


async def test_update_membership_rejects_demoting_the_last_owner(
    db_session: AsyncSession,
) -> None:
    actor = build_user(email="owner@example.com")
    workspace = build_workspace(slug="team-workspace", is_personal=False)
    owner_membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=actor.id,
        role=WorkspaceRole.OWNER,
    )
    db_session.add_all([actor, workspace, owner_membership])
    await db_session.flush()

    with pytest.raises(AppValidationError, match="must keep at least one active owner"):
        await update_membership(
            db_session,
            request=build_test_request(
                path=f"/api/v1/workspaces/{workspace.id}/memberships/{owner_membership.id}",
                method="PATCH",
            ),
            actor=actor,
            workspace_id=workspace.id,
            membership_id=owner_membership.id,
            payload=WorkspaceMembershipUpdateRequest(role=WorkspaceRole.MEMBER),
        )

    assert owner_membership.role == WorkspaceRole.OWNER.value


async def test_concurrent_owner_demotion_and_removal_keep_one_active_owner(
    committed_db_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unique_id = uuid4().hex
    first_owner = build_user(email=f"owner-one-{unique_id}@example.com")
    second_owner = build_user(email=f"owner-two-{unique_id}@example.com")
    workspace = build_workspace(slug=f"owner-race-{unique_id}", is_personal=False)
    first_membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=first_owner.id,
        role=WorkspaceRole.OWNER,
    )
    second_membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=second_owner.id,
        role=WorkspaceRole.OWNER,
    )
    async with committed_db_session_factory() as setup:
        setup.add_all([first_owner, second_owner, workspace, first_membership, second_membership])
        await setup.commit()
        first_owner_id = first_owner.id
        second_owner_id = second_owner.id
        workspace_id = workspace.id
        first_membership_id = first_membership.id
        second_membership_id = second_membership.id

    update_module = importlib.import_module("services.workspaces.memberships.update_membership")
    delete_module = importlib.import_module("services.workspaces.memberships.delete_membership")
    original_lock = update_module.lock_workspace_membership_writes
    both_ready = asyncio.Event()
    arrivals = 0

    async def wait_for_both_mutations(db, *, workspace_id):
        nonlocal arrivals
        arrivals += 1
        if arrivals == 2:
            both_ready.set()
        await asyncio.wait_for(both_ready.wait(), timeout=30)
        await original_lock(db, workspace_id=workspace_id)

    monkeypatch.setattr(
        update_module,
        "lock_workspace_membership_writes",
        wait_for_both_mutations,
    )
    monkeypatch.setattr(
        delete_module,
        "lock_workspace_membership_writes",
        wait_for_both_mutations,
    )

    async def demote_first_owner() -> str | AppValidationError:
        async with committed_db_session_factory() as db:
            actor = await db.get(User, first_owner_id)
            assert actor is not None
            try:
                await update_membership(
                    db,
                    request=build_test_request(
                        path=(
                            f"/api/v1/workspaces/{workspace_id}/memberships/{first_membership_id}"
                        ),
                        method="PATCH",
                    ),
                    actor=actor,
                    workspace_id=workspace_id,
                    membership_id=first_membership_id,
                    payload=WorkspaceMembershipUpdateRequest(role=WorkspaceRole.MEMBER),
                )
                await db.commit()
                return "demoted"
            except AppValidationError as exc:
                await db.rollback()
                return exc

    async def remove_second_owner() -> str | AppValidationError:
        async with committed_db_session_factory() as db:
            actor = await db.get(User, second_owner_id)
            assert actor is not None
            try:
                await delete_membership(
                    db,
                    request=build_test_request(
                        path=(
                            f"/api/v1/workspaces/{workspace_id}/memberships/{second_membership_id}"
                        ),
                        method="DELETE",
                    ),
                    actor=actor,
                    workspace_id=workspace_id,
                    membership_id=second_membership_id,
                )
                await db.commit()
                return "removed"
            except AppValidationError as exc:
                await db.rollback()
                return exc

    try:
        results = await asyncio.wait_for(
            asyncio.gather(demote_first_owner(), remove_second_owner()),
            timeout=30,
        )

        assert sum(isinstance(result, AppValidationError) for result in results) == 1
        error = next(result for result in results if isinstance(result, AppValidationError))
        assert "must keep at least one active owner" in str(error)

        async with committed_db_session_factory() as verify:
            active_owner_ids = set(
                await verify.scalars(
                    select(WorkspaceMembership.user_id).where(
                        WorkspaceMembership.workspace_id == workspace_id,
                        WorkspaceMembership.role == WorkspaceRole.OWNER.value,
                        WorkspaceMembership.deleted.is_(False),
                    )
                )
            )
            assert len(active_owner_ids) == 1
    finally:
        async with committed_db_session_factory() as cleanup:
            await cleanup.execute(delete(AuditEvent).where(AuditEvent.workspace_id == workspace_id))
            await cleanup.execute(
                delete(SecurityEvent).where(
                    SecurityEvent.details["workspace_id"].astext == str(workspace_id)
                )
            )
            await cleanup.execute(
                delete(WorkspaceMembership).where(WorkspaceMembership.workspace_id == workspace_id)
            )
            await cleanup.execute(delete(Workspace).where(Workspace.id == workspace_id))
            await cleanup.execute(
                delete(User).where(User.id.in_([first_owner_id, second_owner_id]))
            )
            await cleanup.commit()


async def test_delete_membership_rejects_non_manager_removing_another_member(
    db_session: AsyncSession,
) -> None:
    actor = build_user(email="member-one@example.com")
    target = build_user(email="member-two@example.com")
    owner = build_user(email="owner@example.com")
    workspace = build_workspace(slug="team-workspace", is_personal=False)
    actor_membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=actor.id,
        role=WorkspaceRole.MEMBER,
    )
    target_membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=target.id,
        role=WorkspaceRole.MEMBER,
    )
    owner_membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=owner.id,
        role=WorkspaceRole.OWNER,
    )
    db_session.add_all(
        [
            actor,
            target,
            owner,
            workspace,
            actor_membership,
            target_membership,
            owner_membership,
        ]
    )
    await db_session.flush()

    with pytest.raises(AuthorizationError, match="Requires higher level role"):
        await delete_membership(
            db_session,
            request=build_test_request(
                path=f"/api/v1/workspaces/{workspace.id}/memberships/{target_membership.id}",
                method="DELETE",
            ),
            actor=actor,
            workspace_id=workspace.id,
            membership_id=target_membership.id,
        )

    assert target_membership.deleted is False


async def test_direct_membership_revokes_matching_pending_invitation(
    db_session: AsyncSession,
) -> None:
    owner = build_user(email="owner@example.com")
    invited = build_user(email="invited@example.com")
    workspace = build_workspace(slug="team-workspace", is_personal=False)
    owner_membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=owner.id,
        role=WorkspaceRole.OWNER,
    )
    raw_token = "dormant-invite-token"
    invitation = WorkspaceInvitation(
        workspace_id=workspace.id,
        email=invited.email,
        role=WorkspaceRole.ADMIN.value,
        invited_by=owner.id,
        token_hash=WorkspaceInvitation.hash_raw_token(raw_token),
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    unrelated_invitation = WorkspaceInvitation(
        workspace_id=workspace.id,
        email="other@example.com",
        role=WorkspaceRole.MEMBER.value,
        invited_by=owner.id,
        token_hash=WorkspaceInvitation.hash_raw_token("unrelated-invite-token"),
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    db_session.add_all(
        [
            owner,
            invited,
            workspace,
            owner_membership,
            invitation,
            unrelated_invitation,
        ]
    )
    await db_session.flush()

    created = await create_membership(
        db_session,
        request=build_test_request(
            path=f"/api/v1/workspaces/{workspace.id}/memberships",
            method="POST",
        ),
        actor=owner,
        workspace_id=workspace.id,
        payload=WorkspaceMembershipCreateRequest(
            user_id=invited.id,
            role=WorkspaceRole.MEMBER,
        ),
    )

    assert invitation.deleted is True
    assert invitation.deleted_by == owner.id
    assert unrelated_invitation.deleted is False

    audit_event = await db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.resource_type == AuditResourceType.WORKSPACE_MEMBERSHIP.value,
            AuditEvent.resource_id == str(created.id),
        )
    )
    assert audit_event is not None
    assert audit_event.details["revoked_invitation_ids"] == [str(invitation.id)]

    await delete_membership(
        db_session,
        request=build_test_request(
            path=f"/api/v1/workspaces/{workspace.id}/memberships/{created.id}",
            method="DELETE",
        ),
        actor=owner,
        workspace_id=workspace.id,
        membership_id=created.id,
    )

    with pytest.raises(AppValidationError, match="Invalid or expired invitation link"):
        await accept_invitation_by_token(
            db_session,
            request=None,
            actor=invited,
            token=raw_token,
        )

    membership = await db_session.get(WorkspaceMembership, created.id)
    assert membership is not None
    assert membership.deleted is True


async def test_invitation_creation_cannot_race_direct_membership(
    committed_db_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unique_id = uuid4().hex
    owner = build_user(email=f"owner-{unique_id}@example.com")
    invited = build_user(email=f"invited-{unique_id}@example.com")
    workspace = build_workspace(slug=f"invite-race-{unique_id}", is_personal=False)
    owner_membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=owner.id,
        role=WorkspaceRole.OWNER,
    )
    async with committed_db_session_factory() as setup:
        setup.add_all([owner, invited, workspace, owner_membership])
        await setup.commit()
        owner_id = owner.id
        invited_id = invited.id
        workspace_id = workspace.id

    membership_module = importlib.import_module("services.workspaces.memberships.create_membership")
    original_get_user = membership_module.get_user_or_raise
    target_user_locked = asyncio.Event()
    allow_membership_creation = asyncio.Event()

    async def pause_after_target_user_lock(*args, **kwargs):
        user = await original_get_user(*args, **kwargs)
        target_user_locked.set()
        await allow_membership_creation.wait()
        return user

    monkeypatch.setattr(
        membership_module,
        "get_user_or_raise",
        pause_after_target_user_lock,
    )

    async def add_member() -> None:
        async with committed_db_session_factory() as db:
            actor = await db.get(User, owner_id)
            assert actor is not None
            await create_membership(
                db,
                request=build_test_request(
                    path=f"/api/v1/workspaces/{workspace_id}/memberships",
                    method="POST",
                ),
                actor=actor,
                workspace_id=workspace_id,
                payload=WorkspaceMembershipCreateRequest(
                    user_id=invited_id,
                    role=WorkspaceRole.MEMBER,
                ),
            )
            await db.commit()

    async def invite_member() -> None:
        async with committed_db_session_factory() as db:
            actor = await db.get(User, owner_id)
            assert actor is not None
            try:
                await create_invitation(
                    db,
                    request=build_test_request(
                        path=f"/api/v1/workspaces/{workspace_id}/invitations",
                        method="POST",
                    ),
                    actor=actor,
                    workspace_id=workspace_id,
                    payload=WorkspaceInvitationCreateRequest(
                        email=invited.email,
                        role=WorkspaceRole.ADMIN,
                    ),
                )
                await db.commit()
            except Exception:
                await db.rollback()
                raise

    membership_task = asyncio.create_task(add_member())
    invitation_task = None
    try:
        await asyncio.wait_for(target_user_locked.wait(), timeout=30)
        invitation_task = asyncio.create_task(invite_member())
        await asyncio.sleep(0.05)
        assert not invitation_task.done()

        allow_membership_creation.set()
        await asyncio.wait_for(membership_task, timeout=30)
        with pytest.raises(ConflictError, match="already a member"):
            await asyncio.wait_for(invitation_task, timeout=30)

        async with committed_db_session_factory() as verify:
            membership = await verify.scalar(
                select(WorkspaceMembership).where(
                    WorkspaceMembership.workspace_id == workspace_id,
                    WorkspaceMembership.user_id == invited_id,
                    WorkspaceMembership.deleted.is_(False),
                )
            )
            invitation = await verify.scalar(
                select(WorkspaceInvitation).where(
                    WorkspaceInvitation.workspace_id == workspace_id,
                    WorkspaceInvitation.email == invited.email,
                    WorkspaceInvitation.deleted.is_(False),
                )
            )
            assert membership is not None
            assert invitation is None
    finally:
        allow_membership_creation.set()
        if not membership_task.done():
            membership_task.cancel()
        if invitation_task is not None and not invitation_task.done():
            invitation_task.cancel()
        tasks = [membership_task]
        if invitation_task is not None:
            tasks.append(invitation_task)
        await asyncio.gather(*tasks, return_exceptions=True)
        async with committed_db_session_factory() as cleanup:
            await cleanup.execute(delete(AuditEvent).where(AuditEvent.workspace_id == workspace_id))
            await cleanup.execute(
                delete(SecurityEvent).where(
                    SecurityEvent.details["workspace_id"].astext == str(workspace_id)
                )
            )
            await cleanup.execute(
                delete(WorkspaceInvitation).where(WorkspaceInvitation.workspace_id == workspace_id)
            )
            await cleanup.execute(
                delete(WorkspaceMembership).where(WorkspaceMembership.workspace_id == workspace_id)
            )
            await cleanup.execute(delete(Workspace).where(Workspace.id == workspace_id))
            await cleanup.execute(delete(User).where(User.id.in_([owner_id, invited_id])))
            await cleanup.commit()


async def test_accept_invitation_by_token_creates_membership_and_records_security_event(
    db_session: AsyncSession,
) -> None:
    owner = build_user(email="owner@example.com")
    invited = build_user(email="invited@example.com")
    workspace = build_workspace(slug="team-workspace", is_personal=False)
    owner_membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=owner.id,
        role=WorkspaceRole.OWNER,
    )
    raw_token = "raw-invite-token-12345"
    invitation = WorkspaceInvitation(
        workspace_id=workspace.id,
        email=invited.email,
        role=WorkspaceRole.ADMIN.value,
        invited_by=owner.id,
        token_hash=WorkspaceInvitation.hash_raw_token(raw_token),
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    db_session.add_all([owner, invited, workspace, owner_membership, invitation])
    await db_session.flush()

    response = await accept_invitation_by_token(
        db_session,
        request=build_test_request(path="/api/v1/workspaces/invitations/accept"),
        actor=invited,
        token=raw_token,
    )

    assert response.status == "accepted"
    assert response.membership.user_id == invited.id
    assert response.membership.role == WorkspaceRole.ADMIN
    assert invitation.accepted_at is not None

    membership = await db_session.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == workspace.id,
            WorkspaceMembership.user_id == invited.id,
            WorkspaceMembership.deleted.is_(False),
        )
    )
    assert membership is not None
    assert membership.role == WorkspaceRole.ADMIN.value

    security_event = await db_session.scalar(
        select(SecurityEvent).where(
            SecurityEvent.event_type == SecurityEventType.WORKSPACE_INVITATION_ACCEPTED.value,
            SecurityEvent.user_email == invited.email,
        )
    )
    assert security_event is not None
    assert security_event.details["invitation_id"] == str(invitation.id)
    assert security_event.details["membership_id"] == str(membership.id)
    assert security_event.details["identity_proof"] == "invitation_token"

    replay = await accept_invitation_by_token(
        db_session,
        request=build_test_request(path="/api/v1/workspaces/invitations/accept"),
        actor=invited,
        token=raw_token,
    )

    assert replay.status == "already_accepted"
    membership_count = await db_session.scalar(
        select(func.count())
        .select_from(WorkspaceMembership)
        .where(
            WorkspaceMembership.workspace_id == workspace.id,
            WorkspaceMembership.user_id == invited.id,
            WorkspaceMembership.deleted.is_(False),
        )
    )
    assert membership_count == 1


async def test_accept_pending_invitations_for_user_accepts_valid_matches_only_and_skips_failures(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = build_user(email="owner@example.com")
    invited = build_user(email="invited@example.com")
    verified_identity = UserAuth(
        user_id=invited.id,
        provider="google",
        provider_user_id="verified-invited-user",
        email=invited.email,
        email_verified=True,
    )
    valid_workspace = build_workspace(slug="valid-team", is_personal=False)
    failing_workspace = build_workspace(slug="failing-team", is_personal=False)
    expired_workspace = build_workspace(slug="expired-team", is_personal=False)
    other_workspace = build_workspace(slug="other-team", is_personal=False)
    owner_memberships = [
        build_workspace_membership(
            workspace_id=workspace.id,
            user_id=owner.id,
            role=WorkspaceRole.OWNER,
        )
        for workspace in [valid_workspace, failing_workspace, expired_workspace, other_workspace]
    ]
    valid_invitation = WorkspaceInvitation(
        workspace_id=valid_workspace.id,
        email=invited.email,
        role=WorkspaceRole.MEMBER.value,
        invited_by=owner.id,
        token_hash=WorkspaceInvitation.hash_raw_token("valid-invite-token"),
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    failing_invitation = WorkspaceInvitation(
        workspace_id=failing_workspace.id,
        email=invited.email,
        role=WorkspaceRole.ADMIN.value,
        invited_by=owner.id,
        token_hash=WorkspaceInvitation.hash_raw_token("failing-invite-token"),
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    expired_invitation = WorkspaceInvitation(
        workspace_id=expired_workspace.id,
        email=invited.email,
        role=WorkspaceRole.ADMIN.value,
        invited_by=owner.id,
        token_hash=WorkspaceInvitation.hash_raw_token("expired-invite-token"),
        expires_at=datetime.now(UTC) - timedelta(days=1),
    )
    other_invitation = WorkspaceInvitation(
        workspace_id=other_workspace.id,
        email="someone-else@example.com",
        role=WorkspaceRole.ADMIN.value,
        invited_by=owner.id,
        token_hash=WorkspaceInvitation.hash_raw_token("other-invite-token"),
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    db_session.add_all(
        [
            owner,
            invited,
            verified_identity,
            valid_workspace,
            failing_workspace,
            expired_workspace,
            other_workspace,
            *owner_memberships,
            valid_invitation,
            failing_invitation,
            expired_invitation,
            other_invitation,
        ]
    )
    await db_session.flush()

    pending_module = importlib.import_module(
        "services.workspaces.invitations.accept_pending_invitations_for_user"
    )
    original_accept_invitation = pending_module.accept_invitation

    async def fake_accept_invitation(*args, **kwargs):
        if kwargs["invitation"].id == failing_invitation.id:
            raise RuntimeError("simulated invite failure")
        return await original_accept_invitation(*args, **kwargs)

    monkeypatch.setattr(pending_module, "accept_invitation", fake_accept_invitation)

    accepted_count = await accept_pending_invitations_for_user(
        db_session,
        user=invited,
        request=build_test_request(path="/api/v1/auth/login"),
    )

    assert accepted_count == 1
    assert valid_invitation.accepted_at is not None
    assert failing_invitation.accepted_at is None
    assert expired_invitation.accepted_at is None
    assert other_invitation.accepted_at is None

    accepted_membership = await db_session.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == valid_workspace.id,
            WorkspaceMembership.user_id == invited.id,
            WorkspaceMembership.deleted.is_(False),
        )
    )
    assert accepted_membership is not None
    assert accepted_membership.role == WorkspaceRole.MEMBER.value

    skipped_membership = await db_session.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == failing_workspace.id,
            WorkspaceMembership.user_id == invited.id,
        )
    )
    assert skipped_membership is None


async def test_accept_pending_invitations_for_user_rejects_unverified_email(
    db_session: AsyncSession,
) -> None:
    owner = build_user(email="owner@example.com")
    invited = build_user(email="unverified@example.com")
    workspace = build_workspace(slug="unverified-team", is_personal=False)
    owner_membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=owner.id,
        role=WorkspaceRole.OWNER,
    )
    invitation = WorkspaceInvitation(
        workspace_id=workspace.id,
        email=invited.email,
        role=WorkspaceRole.ADMIN.value,
        invited_by=owner.id,
        token_hash=WorkspaceInvitation.hash_raw_token("unverified-invite-token"),
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    db_session.add_all([owner, invited, workspace, owner_membership, invitation])
    await db_session.flush()

    accepted_count = await accept_pending_invitations_for_user(
        db_session,
        user=invited,
        request=build_test_request(path="/api/v1/auth/register"),
    )

    assert accepted_count == 0
    assert invitation.accepted_at is None
    membership = await db_session.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == workspace.id,
            WorkspaceMembership.user_id == invited.id,
        )
    )
    assert membership is None


async def test_accept_invitation_by_token_rejects_different_user_email(
    db_session: AsyncSession,
) -> None:
    owner = build_user(email="owner@example.com")
    wrong_user = build_user(email="wrong@example.com")
    workspace = build_workspace(slug="team-workspace", is_personal=False)
    owner_membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=owner.id,
        role=WorkspaceRole.OWNER,
    )
    raw_token = "raw-invite-token-12345"
    invitation = WorkspaceInvitation(
        workspace_id=workspace.id,
        email="invited@example.com",
        role=WorkspaceRole.MEMBER.value,
        invited_by=owner.id,
        token_hash=WorkspaceInvitation.hash_raw_token(raw_token),
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    db_session.add_all([owner, wrong_user, workspace, owner_membership, invitation])
    await db_session.flush()

    with pytest.raises(
        AuthorizationError,
        match=r"sent to i•••@example\.com.*signed in as wrong@example\.com",
    ) as exc_info:
        await accept_invitation_by_token(
            db_session,
            request=None,
            actor=wrong_user,
            token=raw_token,
        )

    assert exc_info.value.details["reason"] == "invitation_email_mismatch"

    assert invitation.accepted_at is None
    membership = await db_session.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == workspace.id,
            WorkspaceMembership.user_id == wrong_user.id,
        )
    )
    assert membership is None


async def test_accept_invitation_by_id_requires_matching_verified_identity(
    db_session: AsyncSession,
) -> None:
    owner = build_user(email="owner@example.com")
    invited = build_user(email="invited@example.com")
    workspace = build_workspace(slug="verified-identity-team", is_personal=False)
    owner_membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=owner.id,
        role=WorkspaceRole.OWNER,
    )
    invitation = WorkspaceInvitation(
        workspace_id=workspace.id,
        email=invited.email,
        role=WorkspaceRole.ADMIN.value,
        invited_by=owner.id,
        token_hash=WorkspaceInvitation.hash_raw_token("verified-identity-token"),
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    db_session.add_all([owner, invited, workspace, owner_membership, invitation])
    await db_session.flush()

    with pytest.raises(AuthorizationError, match="Verify your email"):
        await accept_invitation_by_id(
            db_session,
            actor=invited,
            invitation_id=invitation.id,
        )

    verified_identity = UserAuth(
        user_id=invited.id,
        provider="google",
        provider_user_id="verified-invited-user",
        email=invited.email,
        email_verified=True,
    )
    db_session.add(verified_identity)
    await db_session.flush()

    response = await accept_invitation_by_id(
        db_session,
        actor=invited,
        invitation_id=invitation.id,
        request=build_test_request(path=f"/api/v1/workspaces/invitations/{invitation.id}/accept"),
    )

    assert response.status == "accepted"
    security_event = await db_session.scalar(
        select(SecurityEvent).where(
            SecurityEvent.event_type == SecurityEventType.WORKSPACE_INVITATION_ACCEPTED.value,
            SecurityEvent.user_email == invited.email,
        )
    )
    assert security_event is not None
    assert security_event.details["identity_proof"] == "verified_identity"
    assert security_event.details["verified_identity_id"] == str(verified_identity.id)
