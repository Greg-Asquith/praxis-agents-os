# apps/api/tests/services/integrations/context/test_agent_selected_context.py

"""Accounts an agent can list, and the rules for adding one to a conversation."""

from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import set_session_tenant_context
from core.exceptions.general import AppValidationError, ConflictError, NotFoundError
from models.audit_event import AuditEvent
from services.agents.runtime.tools.contract import IntegrationToolBinding
from services.integrations.context import get_active_context_selection
from services.integrations.context.add_agent_selected_context import add_agent_selected_context
from services.integrations.context.list_available_context import list_available_context
from services.integrations.context.schemas import (
    MAX_ACTIVE_CONTEXT_TARGETS,
    ActiveContextSelectionValue,
    ActiveContextTargets,
)
from tests.factories import (
    build_active_context_selection,
    build_external_credential,
    build_integration_connection,
    build_integration_context_group,
    build_integration_resource,
    build_user,
    build_workspace,
)

BINDINGS = (
    IntegrationToolBinding(
        provider_keys=frozenset({"test_provider", "test_mail"}),
        resource_types=frozenset({"test_resource"}),
    ),
)
RUN_ID = uuid4()


async def _account(db: AsyncSession, data, *, user=None, workspace=None, provider, **overrides):
    """Adds a personal account for `user`, or one that `workspace` owns."""
    owner = user or data["user"]
    tenant = workspace or data["workspace"]
    await set_session_tenant_context(db, workspace_id=tenant.id, user_id=owner.id)
    credential = build_external_credential(
        provider_key=provider, principal_fingerprint=uuid4().hex.ljust(64, "0")
    )
    db.add(credential)
    await db.flush()
    connection = build_integration_connection(
        credential=credential,
        user=owner,
        workspace=workspace,
        owner_user_id=None if workspace else owner.id,
        status="active",
    )
    resource = build_integration_resource(
        connection=connection, external_id=uuid4().hex, enabled=True, **overrides
    )
    db.add_all([connection, resource])
    await db.flush()
    await set_session_tenant_context(db, workspace_id=data["workspace"].id, user_id=data["user"].id)
    return resource


async def _add(db: AsyncSession, data, *targets: ActiveContextSelectionValue, bindings=BINDINGS):
    return await add_agent_selected_context(
        db,
        actor=data["user"],
        workspace=data["workspace"],
        conversation_id=data["conversation"].id,
        run_id=RUN_ID,
        targets=ActiveContextTargets(targets=list(targets)),
        bindings=bindings,
    )


async def _list(db: AsyncSession, data, **filters):
    return await list_available_context(
        db,
        actor=data["user"],
        workspace=data["workspace"],
        conversation_id=data["conversation"].id,
        bindings=BINDINGS,
        **filters,
    )


async def _selected_ids(db: AsyncSession, data) -> set:
    rows = await get_active_context_selection(
        db,
        actor=data["user"],
        workspace=data["workspace"],
        conversation_id=data["conversation"].id,
    )
    return {row.integration_resource_id or row.context_group_id for row in rows}


async def test_adding_keeps_the_persons_selection_and_audits_the_agent(
    db_session: AsyncSession, context_data: dict[str, object]
) -> None:
    mailbox = await _account(
        db_session, context_data, provider="test_mail", display_name="me@example.com"
    )
    db_session.add(
        build_active_context_selection(
            workspace=context_data["workspace"],
            conversation=context_data["conversation"],
            resource=context_data["first"],
        )
    )
    await db_session.flush()

    added = await _add(
        db_session, context_data, ActiveContextSelectionValue.for_resource(mailbox.id)
    )

    assert [(entry.display_name, entry.is_personal) for entry in added.entries] == [
        ("me@example.com", True)
    ]
    assert await _selected_ids(db_session, context_data) == {context_data["first"].id, mailbox.id}
    event = await db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.resource_type == "active_context_selection",
            AuditEvent.workspace_id == context_data["workspace"].id,
        )
    )
    assert (event.details["source"], event.details["run_id"]) == ("agent", str(RUN_ID))
    assert [target["integration_resource_id"] for target in event.details["targets"]] == [
        str(mailbox.id)
    ]


@pytest.mark.parametrize("saved", ["unavailable", "deleted_group"])
@pytest.mark.parametrize("requested", ["resource", "group"])
async def test_a_provider_with_any_selection_is_refused(
    db_session: AsyncSession, context_data: dict[str, object], saved: str, requested: str
) -> None:
    workspace, user = context_data["workspace"], context_data["user"]
    first, second = context_data["first"], context_data["second"]
    saved_group = build_integration_context_group(
        workspace=workspace, user=user, resources=[first], name="Saved"
    )
    requested_group = build_integration_context_group(
        workspace=workspace, user=user, resources=[second], name="Requested"
    )
    db_session.add_all([saved_group, requested_group])
    if saved == "unavailable":
        first.enabled = False
    else:
        saved_group.deleted = True
    await db_session.flush()
    db_session.add(
        build_active_context_selection(
            workspace=workspace,
            conversation=context_data["conversation"],
            **({"resource": first} if saved == "unavailable" else {"group": saved_group}),
        )
    )
    await db_session.flush()
    before = await _selected_ids(db_session, context_data)

    with pytest.raises(ConflictError, match="First resource is already selected"):
        await _add(
            db_session,
            context_data,
            ActiveContextSelectionValue.for_resource(second.id)
            if requested == "resource"
            else ActiveContextSelectionValue.for_context_group(requested_group.id),
        )

    assert await _selected_ids(db_session, context_data) == before


async def test_other_peoples_and_other_workspaces_accounts_are_never_offered(
    db_session: AsyncSession, context_data: dict[str, object]
) -> None:
    other_user = build_user(email=f"other-{uuid4().hex}@example.com")
    other_workspace = build_workspace(slug=f"other-{uuid4().hex[:8]}")
    db_session.add_all([other_user, other_workspace])
    await db_session.flush()
    mine = await _account(db_session, context_data, provider="test_mail", display_name="Mine")
    personal = await _account(
        db_session, context_data, user=other_user, provider="test_mail", display_name="Theirs"
    )
    foreign = await _account(
        db_session,
        context_data,
        user=other_user,
        workspace=other_workspace,
        provider="test_mail",
        display_name="Foreign",
    )

    listed = await _list(db_session, context_data, provider_key="test_mail")

    assert [(account.id, account.personal) for account in listed.accounts] == [(mine.id, True)]
    assert listed.total_accounts == 1
    for hidden in (personal, foreign):
        with pytest.raises(NotFoundError):
            await _add(
                db_session, context_data, ActiveContextSelectionValue.for_resource(hidden.id)
            )
    assert await _selected_ids(db_session, context_data) == set()


async def test_only_usable_accounts_the_agents_tools_can_reach_are_listed_or_added(
    db_session: AsyncSession, context_data: dict[str, object]
) -> None:
    context_data["first"].enabled = False
    unbound = await _account(
        db_session, context_data, provider="test_mail", resource_type="test_calendar"
    )
    group = build_integration_context_group(
        workspace=context_data["workspace"],
        user=context_data["user"],
        resources=[context_data["first"], context_data["second"]],
        name="Acme",
    )
    unusable_group = build_integration_context_group(
        workspace=context_data["workspace"],
        user=context_data["user"],
        resources=[context_data["first"]],
        name="Unusable",
    )
    db_session.add_all([group, unusable_group])
    await db_session.flush()

    listed = await _list(db_session, context_data)
    assert [account.id for account in listed.accounts] == [context_data["second"].id]
    assert [(item.name, item.accounts) for item in listed.groups] == [("Acme", ["Second resource"])]
    assert (await _list(db_session, context_data, search="no match")).total_accounts == 0

    for target in (
        ActiveContextSelectionValue.for_resource(context_data["first"].id),
        ActiveContextSelectionValue.for_resource(unbound.id),
        ActiveContextSelectionValue.for_context_group(unusable_group.id),
    ):
        with pytest.raises(AppValidationError):
            await _add(db_session, context_data, target)
    # A group needs only one account that the agent's tools can use.
    added = await _add(
        db_session, context_data, ActiveContextSelectionValue.for_context_group(group.id)
    )
    assert [entry.display_name for entry in added.entries] == ["Second resource"]
    assert [item.reason for item in added.unavailable] == ["resource_disabled"]


async def test_a_group_that_would_push_accounts_out_of_the_selection_is_refused(
    db_session: AsyncSession, context_data: dict[str, object]
) -> None:
    mailbox = await _account(db_session, context_data, provider="test_mail")
    members = [
        build_integration_resource(
            connection=context_data["connection"], external_id=f"member-{index}", enabled=True
        )
        for index in range(MAX_ACTIVE_CONTEXT_TARGETS)
    ]
    db_session.add_all(members)
    await db_session.flush()
    group = build_integration_context_group(
        workspace=context_data["workspace"], user=context_data["user"], resources=members
    )
    db_session.add(group)
    await db_session.flush()
    db_session.add(
        build_active_context_selection(
            workspace=context_data["workspace"],
            conversation=context_data["conversation"],
            resource=mailbox,
        )
    )
    await db_session.flush()

    with pytest.raises(AppValidationError, match="up to 20"):
        await _add(
            db_session, context_data, ActiveContextSelectionValue.for_context_group(group.id)
        )
