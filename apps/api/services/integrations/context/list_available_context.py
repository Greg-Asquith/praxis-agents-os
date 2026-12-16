# apps/api/services/integrations/context/list_available_context.py

"""List the accounts and Context Groups an agent can select for the acting person."""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import ColumnElement, func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from models.integration_context import (
    ActiveContextSelection,
    IntegrationContextGroup,
    IntegrationContextGroupMember,
)
from models.integrations import IntegrationConnection, IntegrationResource
from models.user import User
from models.workspace import Workspace
from services.integrations.context.domain import IntegrationBinding
from services.integrations.context.get_active_context_selection import (
    get_active_context_selection,
)
from services.integrations.context.schemas import (
    ActiveContextSelectionValue,
    AvailableContextAccount,
    AvailableContextGroup,
    AvailableContextRead,
)
from services.integrations.context.utils import (
    bound_resource_types,
    load_target_resources,
    usable_resource_conditions,
    visible_connection_condition,
)
from services.integrations.manifest import provider_label
from utils.search import contains_pattern

MAX_LISTED_ROWS = 50
# Leaves most of the page for accounts in a workspace with many groups.
MAX_LISTED_GROUPS = 15


async def list_available_context(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    conversation_id: UUID,
    bindings: Collection[IntegrationBinding],
    provider_key: str | None = None,
    search: str | None = None,
) -> AvailableContextRead:
    """Returns what the actor could pick by hand, limited to accounts the bindings can use.

    Args:
        bindings: The account bindings of the agent's tools.
        provider_key: Only accounts of this provider, and groups that hold one.
        search: Only accounts and groups whose name or account contains this text.
    """
    selections = await get_active_context_selection(
        db, actor=actor, workspace=workspace, conversation_id=conversation_id
    )
    search = (search or "").strip()
    groups = await _matching_groups(
        db,
        actor=actor,
        workspace=workspace,
        selections=selections,
        bindings=bindings,
        provider_key=provider_key,
        search=search,
    )
    listed_groups = groups[:MAX_LISTED_GROUPS]

    conditions = [
        *_selectable_conditions(actor=actor, workspace=workspace),
        tuple_(IntegrationConnection.provider_key, IntegrationResource.resource_type).in_(
            bound_resource_types(bindings)
        ),
    ]
    if provider_key:
        conditions.append(IntegrationConnection.provider_key == provider_key)
    if search:
        pattern = contains_pattern(search)
        conditions.append(
            or_(
                IntegrationResource.display_name.ilike(pattern, escape="\\"),
                IntegrationResource.external_id.ilike(pattern, escape="\\"),
                IntegrationConnection.label.ilike(pattern, escape="\\"),
            )
        )
    accounts = (
        select(IntegrationResource, IntegrationConnection)
        .join(IntegrationConnection, IntegrationConnection.id == IntegrationResource.connection_id)
        .where(*conditions)
    )
    total_accounts = await db.scalar(
        select(func.count()).select_from(
            accounts.with_only_columns(IntegrationResource.id).subquery()
        )
    )
    rows = await db.execute(
        accounts.order_by(
            IntegrationConnection.provider_key,
            func.lower(IntegrationResource.display_name),
            IntegrationResource.id,
        ).limit(MAX_LISTED_ROWS - len(listed_groups))
    )
    selected_ids = {
        resource.id
        for resources in await load_target_resources(
            db,
            targets=[ActiveContextSelectionValue.from_selection(row) for row in selections],
            workspace=workspace,
        )
        for resource, _connection in resources
    }
    return AvailableContextRead(
        accounts=[
            AvailableContextAccount(
                id=resource.id,
                name=resource.display_name,
                provider=connection.provider_key,
                provider_name=provider_label(connection.provider_key),
                type=resource.resource_type,
                connection=connection.label,
                personal=connection.owner_workspace_id is None,
                read_only=not (resource.writable and resource.permissions_metadata),
                selected=resource.id in selected_ids,
            )
            for resource, connection in rows
        ],
        total_accounts=total_accounts or 0,
        groups=listed_groups,
        total_groups=len(groups),
    )


async def _matching_groups(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    selections: Collection[ActiveContextSelection],
    bindings: Collection[IntegrationBinding],
    provider_key: str | None,
    search: str,
) -> list[AvailableContextGroup]:
    """Returns the groups holding at least one account that the bindings and provider match."""
    rows = await db.execute(
        select(
            IntegrationContextGroup.id,
            IntegrationContextGroup.name,
            IntegrationResource.display_name,
            IntegrationResource.resource_type,
            IntegrationConnection.provider_key,
        )
        .join(
            IntegrationContextGroupMember,
            IntegrationContextGroupMember.group_id == IntegrationContextGroup.id,
        )
        .join(
            IntegrationResource,
            IntegrationResource.id == IntegrationContextGroupMember.integration_resource_id,
        )
        .join(IntegrationConnection, IntegrationConnection.id == IntegrationResource.connection_id)
        .where(
            IntegrationContextGroup.workspace_id == workspace.id,
            IntegrationContextGroup.deleted.is_(False),
            *_selectable_conditions(actor=actor, workspace=workspace),
        )
        .order_by(
            func.lower(IntegrationContextGroup.name),
            IntegrationContextGroup.id,
            func.lower(IntegrationResource.display_name),
        )
    )
    selected_ids = {row.context_group_id for row in selections}
    bound = bound_resource_types(bindings)
    groups: dict[UUID, AvailableContextGroup] = {}
    usable_ids: set[UUID] = set()
    for group_id, name, account, resource_type, account_provider in rows:
        group = groups.setdefault(
            group_id,
            AvailableContextGroup(
                id=group_id, name=name, accounts=[], selected=group_id in selected_ids
            ),
        )
        group.accounts.append(account)
        if (account_provider, resource_type) in bound and provider_key in (None, account_provider):
            usable_ids.add(group_id)
    needle = search.casefold()
    return [
        group
        for group in groups.values()
        if group.id in usable_ids
        and any(needle in text.casefold() for text in (group.name, *group.accounts))
    ]


def _selectable_conditions(*, actor: User, workspace: Workspace) -> tuple[ColumnElement[bool], ...]:
    return (
        visible_connection_condition(user_id=actor.id, workspace_id=workspace.id),
        *usable_resource_conditions(),
    )
