# apps/api/tests/services/integrations/context/test_default_context.py

"""Saving a workspace default active context and resolving it for one person."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import set_session_tenant_context
from core.exceptions.auth import AuthorizationError
from core.exceptions.general import AppValidationError
from integrations.outlook_mail import PROVIDER as OUTLOOK_MAIL
from models.agent import Agent
from models.audit_event import AuditEvent
from models.integrations import IntegrationResource
from models.user import User
from models.workspace import Workspace, WorkspaceRole
from services.integrations.context import (
    resolve_default_context_targets,
    set_default_context,
    set_member_default_context,
)
from services.integrations.context.schemas import (
    ActiveContextSelectionValue,
    ActiveContextTargets,
    DefaultContextTargets,
    PersonalProviderTarget,
)
from services.integrations.plugin import PROVIDER_PLUGINS
from tests.factories import (
    build_external_credential,
    build_integration_connection,
    build_integration_resource,
    build_user,
    build_workspace,
    build_workspace_membership,
)

GMAIL = PersonalProviderTarget(provider_key="gmail")


def _defaults(*targets) -> DefaultContextTargets:
    return DefaultContextTargets(
        targets=[
            target.root if isinstance(target, ActiveContextSelectionValue) else target
            for target in targets
        ]
    )


async def _add_member(
    db: AsyncSession,
    workspace: Workspace,
    *,
    role: WorkspaceRole = WorkspaceRole.MEMBER,
) -> User:
    user = build_user(email=f"default-context-{uuid4().hex}@example.com")
    db.add(user)
    await db.flush()
    db.add(build_workspace_membership(workspace_id=workspace.id, user_id=user.id, role=role))
    await db.flush()
    return user


async def _personal_mailbox(
    db: AsyncSession,
    *,
    user: User,
    workspace: Workspace,
    status: str = "active",
    connected_at: datetime | None = None,
    name: str = "Inbox",
) -> IntegrationResource:
    """Adds a Gmail connection owned by the user, with one mailbox resource."""
    await set_session_tenant_context(db, workspace_id=workspace.id, user_id=user.id)
    credential = build_external_credential(
        provider_key="gmail",
        principal_fingerprint=uuid4().hex.ljust(64, "0"),
    )
    connection = build_integration_connection(
        credential=credential,
        user=user,
        owner_user_id=user.id,
        status=status,
        created_at=connected_at or datetime.now(UTC),
    )
    resource = build_integration_resource(
        connection=connection,
        resource_type="mailbox",
        external_id=uuid4().hex,
        display_name=name,
        enabled=True,
    )
    db.add_all([credential, connection])
    await db.flush()
    db.add(resource)
    await db.flush()
    return resource


async def _save_default(db: AsyncSession, workspace: Workspace, targets) -> None:
    workspace.default_active_context = targets.model_dump(mode="json")
    await db.flush()


def _resource_ids(resolved) -> list:
    return [target.integration_resource_id for target in resolved.targets.targets]


async def test_personal_provider_resolves_to_the_persons_own_mailbox_before_a_shared_one(
    db_session: AsyncSession, context_data: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(PROVIDER_PLUGINS, "outlook_mail", OUTLOOK_MAIL)
    workspace, user = context_data["workspace"], context_data["user"]
    credential = build_external_credential(provider_key="outlook_mail")
    connection = build_integration_connection(
        credential=credential, user=user, owner_user_id=user.id, status="active"
    )
    own, shared = (
        build_integration_resource(
            connection=connection,
            resource_type=resource_type,
            external_id=address,
            display_name=address,
            enabled=True,
        )
        for resource_type, address in (
            ("outlook_mailbox", "dana@example.com"),
            ("outlook_shared_mailbox", "accounts@example.com"),
        )
    )
    db_session.add_all([credential, connection, own, shared])
    await db_session.flush()
    await _save_default(
        db_session, workspace, _defaults(PersonalProviderTarget(provider_key="outlook_mail"))
    )

    resolved = await resolve_default_context_targets(db_session, actor=user, workspace=workspace)

    assert _resource_ids(resolved) == [own.id]


async def test_personal_provider_resolves_to_each_person_own_account_only(
    db_session: AsyncSession,
    context_data: dict[str, object],
) -> None:
    workspace = context_data["workspace"]
    owner = context_data["user"]
    member = await _add_member(db_session, workspace)
    owner_mailbox = await _personal_mailbox(db_session, user=owner, workspace=workspace)
    await _save_default(db_session, workspace, _defaults(GMAIL))

    await set_session_tenant_context(db_session, workspace_id=workspace.id, user_id=owner.id)
    for_owner = await resolve_default_context_targets(db_session, actor=owner, workspace=workspace)
    await set_session_tenant_context(db_session, workspace_id=workspace.id, user_id=member.id)
    for_member = await resolve_default_context_targets(
        db_session, actor=member, workspace=workspace
    )

    assert _resource_ids(for_owner) == [owner_mailbox.id]
    assert for_owner.missing_provider_keys == ()
    assert _resource_ids(for_member) == []
    assert for_member.missing_provider_keys == ("gmail",)


async def test_personal_provider_picks_earliest_active_connection_and_skips_reauth(
    db_session: AsyncSession,
    context_data: dict[str, object],
) -> None:
    workspace = context_data["workspace"]
    user = context_data["user"]
    first = datetime.now(UTC) - timedelta(days=3)
    await _personal_mailbox(
        db_session, user=user, workspace=workspace, status="needs_reauth", connected_at=first
    )
    await _personal_mailbox(
        db_session,
        user=user,
        workspace=workspace,
        status="degraded",
        connected_at=first + timedelta(days=1),
    )
    expected = await _personal_mailbox(
        db_session,
        user=user,
        workspace=workspace,
        connected_at=first + timedelta(days=2),
    )
    await _personal_mailbox(db_session, user=user, workspace=workspace, name="Later")
    await _save_default(db_session, workspace, _defaults(GMAIL))

    resolved = await resolve_default_context_targets(db_session, actor=user, workspace=workspace)

    assert _resource_ids(resolved) == [expected.id]


async def test_resolution_drops_a_removed_resource_and_keeps_the_rest(
    db_session: AsyncSession,
    context_data: dict[str, object],
) -> None:
    removed = context_data["first"]
    kept = context_data["second"]
    defaults = _defaults(
        ActiveContextSelectionValue.for_resource(removed.id),
        ActiveContextSelectionValue.for_resource(kept.id),
    )
    await _save_default(db_session, context_data["workspace"], defaults)
    removed.availability = "removed"
    await db_session.flush()

    resolved = await resolve_default_context_targets(
        db_session, actor=context_data["user"], workspace=context_data["workspace"]
    )

    assert _resource_ids(resolved) == [kept.id]
    assert [target.integration_resource_id for target in resolved.stale_targets] == [removed.id]


async def test_team_default_rejects_person_owned_and_other_workspace_resources(
    db_session: AsyncSession,
    context_data: dict[str, object],
) -> None:
    workspace = context_data["workspace"]
    admin = await _add_member(db_session, workspace, role=WorkspaceRole.ADMIN)
    own_mailbox = await _personal_mailbox(db_session, user=admin, workspace=workspace)
    other_workspace = build_workspace(slug=f"other-{uuid4().hex[:8]}")
    db_session.add(other_workspace)
    await db_session.flush()
    await set_session_tenant_context(db_session, workspace_id=other_workspace.id, user_id=admin.id)
    credential = build_external_credential(principal_fingerprint=uuid4().hex.ljust(64, "0"))
    other_connection = build_integration_connection(
        credential=credential, user=admin, workspace=other_workspace, status="active"
    )
    other_resource = build_integration_resource(connection=other_connection)
    db_session.add_all([credential, other_connection])
    await db_session.flush()
    db_session.add(other_resource)
    await db_session.flush()
    await set_session_tenant_context(db_session, workspace_id=workspace.id, user_id=admin.id)

    for resource in (own_mailbox, other_resource):
        with pytest.raises(AppValidationError):
            await set_default_context(
                db_session,
                request=None,
                actor=admin,
                workspace_id=workspace.id,
                targets=_defaults(ActiveContextSelectionValue.for_resource(resource.id)),
            )
    assert workspace.default_active_context is None


async def test_personal_workspace_default_takes_exact_accounts_not_providers(
    db_session: AsyncSession,
) -> None:
    owner = build_user(email=f"personal-default-{uuid4().hex}@example.com")
    workspace = build_workspace(slug=f"personal-{uuid4().hex[:8]}", is_personal=True)
    db_session.add_all([owner, workspace])
    await db_session.flush()
    db_session.add(
        build_workspace_membership(
            workspace_id=workspace.id, user_id=owner.id, role=WorkspaceRole.OWNER
        )
    )
    await db_session.flush()
    mailbox = await _personal_mailbox(db_session, user=owner, workspace=workspace)

    with pytest.raises(AppValidationError):
        await set_default_context(
            db_session,
            request=None,
            actor=owner,
            workspace_id=workspace.id,
            targets=_defaults(GMAIL),
        )
    await set_default_context(
        db_session,
        request=None,
        actor=owner,
        workspace_id=workspace.id,
        targets=_defaults(ActiveContextSelectionValue.for_resource(mailbox.id)),
    )

    resolved = await resolve_default_context_targets(db_session, actor=owner, workspace=workspace)
    assert _resource_ids(resolved) == [mailbox.id]
    event = await db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.workspace_id == workspace.id,
            AuditEvent.resource_type == "workspace",
        )
    )
    assert event is not None
    assert event.details["default_active_context"]["value"] == [
        {"type": "resource", "integration_resource_id": str(mailbox.id)}
    ]


async def test_member_cannot_save_the_workspace_default(
    db_session: AsyncSession,
    context_data: dict[str, object],
) -> None:
    with pytest.raises(AuthorizationError):
        await set_default_context(
            db_session,
            request=None,
            actor=context_data["user"],
            workspace_id=context_data["workspace"].id,
            targets=_defaults(ActiveContextSelectionValue.for_resource(context_data["first"].id)),
        )


async def test_member_default_replaces_workspace_default_for_that_member_only(
    db_session: AsyncSession,
    context_data: dict[str, object],
) -> None:
    workspace = context_data["workspace"]
    other = context_data["user"]
    member = await _add_member(db_session, workspace, role=WorkspaceRole.READ_ONLY)
    own_mailbox = await _personal_mailbox(db_session, user=member, workspace=workspace)
    await _save_default(
        db_session,
        workspace,
        _defaults(ActiveContextSelectionValue.for_resource(context_data["first"].id)),
    )

    await set_member_default_context(
        db_session,
        request=None,
        actor=member,
        workspace_id=workspace.id,
        targets=ActiveContextTargets(
            targets=[ActiveContextSelectionValue.for_resource(own_mailbox.id)]
        ),
    )
    for_member = await resolve_default_context_targets(
        db_session, actor=member, workspace=workspace
    )
    await set_session_tenant_context(db_session, workspace_id=workspace.id, user_id=other.id)
    for_other = await resolve_default_context_targets(db_session, actor=other, workspace=workspace)

    assert _resource_ids(for_member) == [own_mailbox.id]
    assert for_member.source == "member"
    assert _resource_ids(for_other) == [context_data["first"].id]

    await set_session_tenant_context(db_session, workspace_id=workspace.id, user_id=member.id)
    await set_member_default_context(
        db_session, request=None, actor=member, workspace_id=workspace.id, targets=None
    )
    cleared = await resolve_default_context_targets(db_session, actor=member, workspace=workspace)
    assert _resource_ids(cleared) == [context_data["first"].id]
    assert cleared.source == "workspace"


def _agent(workspace: Workspace, creator: User, *targets) -> Agent:
    return Agent(
        name="Client Agent",
        slug=f"client-{uuid4().hex[:8]}",
        instructions="Help the client.",
        workspace_id=workspace.id,
        created_by=creator.id,
        default_active_context=_defaults(*targets).model_dump(mode="json") if targets else None,
    )


async def test_agent_default_comes_before_the_member_and_workspace_defaults(
    db_session: AsyncSession,
    context_data: dict[str, object],
) -> None:
    workspace = context_data["workspace"]
    user = context_data["user"]
    await _save_default(
        db_session,
        workspace,
        _defaults(ActiveContextSelectionValue.for_resource(context_data["first"].id)),
    )
    own_mailbox = await _personal_mailbox(db_session, user=user, workspace=workspace)
    await set_member_default_context(
        db_session,
        request=None,
        actor=user,
        workspace_id=workspace.id,
        targets=ActiveContextTargets(
            targets=[ActiveContextSelectionValue.for_resource(own_mailbox.id)]
        ),
    )
    with_default = _agent(
        workspace, user, ActiveContextSelectionValue.for_resource(context_data["second"].id)
    )
    without_default = _agent(workspace, user)
    unconnected = _agent(workspace, user, PersonalProviderTarget(provider_key="notion"))

    resolved = {
        agent.slug: await resolve_default_context_targets(
            db_session, actor=user, workspace=workspace, agent=agent
        )
        for agent in (with_default, without_default, unconnected)
    }

    assert _resource_ids(resolved[with_default.slug]) == [context_data["second"].id]
    assert resolved[with_default.slug].source == "agent"
    assert _resource_ids(resolved[without_default.slug]) == [own_mailbox.id]
    assert resolved[without_default.slug].source == "member"
    # A default that resolves to nothing doesn't fall through to another level's accounts.
    assert _resource_ids(resolved[unconnected.slug]) == []
    assert resolved[unconnected.slug].source == "agent"
    assert resolved[unconnected.slug].missing_provider_keys == ("notion",)


async def test_agent_default_personal_provider_prefers_the_account_the_person_saved(
    db_session: AsyncSession,
    context_data: dict[str, object],
) -> None:
    workspace = context_data["workspace"]
    user = context_data["user"]
    first = await _personal_mailbox(
        db_session,
        user=user,
        workspace=workspace,
        connected_at=datetime.now(UTC) - timedelta(days=1),
    )
    saved = await _personal_mailbox(db_session, user=user, workspace=workspace, name="Client")
    agent = _agent(workspace, user, GMAIL)

    async def resolve() -> list:
        return _resource_ids(
            await resolve_default_context_targets(
                db_session, actor=user, workspace=workspace, agent=agent
            )
        )

    assert await resolve() == [first.id]

    # The workspace resource they also saved stays out: only their mailbox choice carries over.
    await set_member_default_context(
        db_session,
        request=None,
        actor=user,
        workspace_id=workspace.id,
        targets=ActiveContextTargets(
            targets=[
                ActiveContextSelectionValue.for_resource(saved.id),
                ActiveContextSelectionValue.for_resource(context_data["first"].id),
            ]
        ),
    )
    assert await resolve() == [saved.id]

    saved.enabled = False
    await db_session.flush()
    assert await resolve() == [first.id]
