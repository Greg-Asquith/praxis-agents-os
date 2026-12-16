# apps/api/services/integrations/context/utils.py

"""Lookup, validation, and response helpers for integration context services."""

from collections import defaultdict
from collections.abc import Collection, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.exceptions.general import AppValidationError, ConflictError, NotFoundError
from models.integration_context import IntegrationContextGroup, IntegrationContextGroupMember
from models.integrations import IntegrationConnection, IntegrationResource
from models.user import User
from models.workspace import Workspace
from services.integrations.context.domain import IntegrationBinding, UnavailableReason
from services.integrations.context.schemas import (
    ActiveContextSelectionValue,
    ActiveContextTargets,
    ContextGroupRead,
    DefaultContextTargets,
    PersonalProviderTarget,
)
from services.integrations.domain import (
    CONNECTION_STATUS_ACTIVE,
    CONNECTION_STATUS_DEGRADED,
    CONNECTION_STATUS_ERROR,
    CONNECTION_STATUS_NEEDS_CREDENTIAL,
    CONNECTION_STATUS_NEEDS_REAUTH,
    CONNECTION_STATUS_REVOKED,
)
from services.integrations.manifest import PROVIDER_MANIFESTS

CONTEXT_GROUP_NAME_UNIQUE_CONSTRAINT = "uq_integration_context_groups_workspace_name"


def sanitize_context_error(message: str, *, max_chars: int = 1000) -> str:
    """Bound an operation error and remove control characters from model-visible text."""
    sanitized = " ".join(message.split())
    return sanitized[:max_chars]


def normalize_context_group_name(name: str) -> str:
    normalized = name.strip()
    if not normalized:
        raise AppValidationError("Context group name cannot be blank", field="name")
    if len(normalized) > 120:
        raise AppValidationError(
            "Context group name must be 120 characters or fewer",
            field="name",
        )
    return normalized


def is_personal_provider(provider_key: str) -> bool:
    """Checks whether the provider is registered as one each person connects themselves."""
    manifest = PROVIDER_MANIFESTS.get(provider_key)
    return manifest is not None and manifest.owner_scope == "user"


def usable_resource_conditions() -> tuple[ColumnElement[bool], ...]:
    """Returns the SQL conditions for an enabled resource on an active or degraded connection."""
    return (
        IntegrationConnection.deleted.is_(False),
        IntegrationConnection.status.in_((CONNECTION_STATUS_ACTIVE, CONNECTION_STATUS_DEGRADED)),
        IntegrationResource.enabled.is_(True),
        IntegrationResource.deleted.is_(False),
        IntegrationResource.availability != "removed",
        IntegrationResource.removed_at.is_(None),
    )


def context_unavailable_reason(
    resource: IntegrationResource,
    connection: IntegrationConnection,
) -> UnavailableReason | None:
    """Returns why a selected resource can't be used now, or `None` when it can."""
    if resource.deleted or resource.availability == "removed" or resource.removed_at is not None:
        return "resource_removed"
    if not resource.enabled:
        return "resource_disabled"
    if connection.deleted or connection.status == CONNECTION_STATUS_REVOKED:
        return "connection_revoked"
    if connection.status == CONNECTION_STATUS_NEEDS_REAUTH:
        return "connection_needs_reauth"
    if connection.status == CONNECTION_STATUS_NEEDS_CREDENTIAL:
        return "connection_needs_credential"
    if connection.status == CONNECTION_STATUS_ERROR:
        return "connection_error"
    if connection.status not in {CONNECTION_STATUS_ACTIVE, CONNECTION_STATUS_DEGRADED}:
        return "connection_inactive"
    return None


async def load_selection_resource(
    db: AsyncSession,
    *,
    resource_id: UUID,
    actor: User,
    workspace: Workspace,
) -> IntegrationResource:
    row = (
        await db.execute(
            select(IntegrationResource, IntegrationConnection)
            .join(
                IntegrationConnection,
                IntegrationConnection.id == IntegrationResource.connection_id,
            )
            .where(IntegrationResource.id == resource_id)
        )
    ).one_or_none()
    if row is None:
        raise NotFoundError(
            "Integration resource not found",
            resource_type="integration_resource",
            resource_id=str(resource_id),
        )
    resource, connection = row
    if not is_connection_visible(connection, actor=actor, workspace=workspace):
        raise NotFoundError(
            "Integration resource not found",
            resource_type="integration_resource",
            resource_id=str(resource_id),
        )
    if resource.deleted or connection.deleted:
        raise AppValidationError(
            "Selected integration resource is no longer available",
            field="integration_resource_id",
        )
    return resource


async def load_selection_group(
    db: AsyncSession,
    *,
    group_id: UUID,
    workspace: Workspace,
) -> IntegrationContextGroup:
    group = await db.get(IntegrationContextGroup, group_id)
    if group is None:
        raise NotFoundError(
            "Context group not found",
            resource_type="integration_context_group",
            resource_id=str(group_id),
        )
    if group.workspace_id != workspace.id:
        raise NotFoundError(
            "Context group not found",
            resource_type="integration_context_group",
            resource_id=str(group_id),
        )
    if group.deleted:
        raise AppValidationError(
            "Selected context group is no longer available",
            field="context_group_id",
        )
    return group


async def validate_active_context_targets(
    db: AsyncSession,
    *,
    targets: ActiveContextTargets,
    actor: User,
    workspace: Workspace,
) -> None:
    """Validate every active-context target for the acting user and workspace."""
    for target in targets.targets:
        if target.type == "resource":
            resource_id = target.integration_resource_id
            if resource_id is None:  # pragma: no cover - enforced by the tagged schema
                raise RuntimeError("Resource selection has no resource target")
            await load_selection_resource(
                db,
                resource_id=resource_id,
                actor=actor,
                workspace=workspace,
            )
        else:
            group_id = target.context_group_id
            if group_id is None:  # pragma: no cover - enforced by the tagged schema
                raise RuntimeError("Context group selection has no group target")
            await load_selection_group(db, group_id=group_id, workspace=workspace)


async def validate_default_context_targets(
    db: AsyncSession,
    *,
    targets: DefaultContextTargets,
    actor: User,
    workspace: Workspace,
    field: str = "targets",
) -> None:
    """Validates the targets of a workspace or agent default.

    A team workspace takes its own resources, its Context Groups, and personal providers.
    A personal workspace takes exact accounts.

    Args:
        field: The request field that validation errors name.
    """
    resource_ids: list[UUID] = []
    for target in targets.targets:
        if isinstance(target, PersonalProviderTarget):
            _validate_personal_provider(target, workspace=workspace, field=field)
            continue
        value = ActiveContextSelectionValue(target)
        if value.context_group_id is not None:
            await load_selection_group(db, group_id=value.context_group_id, workspace=workspace)
        elif value.integration_resource_id is not None:
            resource_ids.append(value.integration_resource_id)
    # A team default holds workspace-owned resources only, as Context Groups do.
    try:
        await load_workspace_resources(
            db,
            resource_ids=resource_ids,
            actor=actor,
            workspace=workspace,
        )
    except AppValidationError as exc:
        raise AppValidationError(
            "Some accounts in the default aren't available to this workspace",
            field=field,
        ) from exc


def _validate_personal_provider(
    target: PersonalProviderTarget, *, workspace: Workspace, field: str
) -> None:
    if workspace.is_personal:
        raise AppValidationError(
            "Choose the exact accounts to use in a personal workspace",
            field=field,
        )
    if not is_personal_provider(target.provider_key):
        raise AppValidationError(
            "Only integrations each person connects themselves can be used this way",
            field=field,
        )


def default_context_column_value(targets: DefaultContextTargets | None) -> dict[str, Any] | None:
    """Returns the JSON to store for a default, or `None` when it has no targets."""
    return targets.model_dump(mode="json") if targets and targets.targets else None


def default_context_audit_details(
    previous: dict[str, Any] | None, value: dict[str, Any] | None
) -> dict[str, list[Any]]:
    """Returns the targets before and after a change to a stored default."""
    return {
        "previous": (previous or {}).get("targets", []),
        "value": (value or {}).get("targets", []),
    }


async def load_target_resources(
    db: AsyncSession,
    *,
    targets: Sequence[ActiveContextSelectionValue],
    workspace: Workspace,
) -> list[list[tuple[IntegrationResource, IntegrationConnection]]]:
    """Returns the resources behind each target, in target order.

    Includes resources that are unavailable, in a deleted group, or connected by someone
    else. Callers check access before they use or name one.
    """
    member_ids: dict[UUID, list[UUID]] = defaultdict(list)
    group_ids = [group_id for target in targets if (group_id := target.context_group_id)]
    if group_ids:
        rows = await db.execute(
            select(
                IntegrationContextGroupMember.group_id,
                IntegrationContextGroupMember.integration_resource_id,
            )
            .join(
                IntegrationContextGroup,
                IntegrationContextGroup.id == IntegrationContextGroupMember.group_id,
            )
            .where(
                IntegrationContextGroup.id.in_(group_ids),
                IntegrationContextGroup.workspace_id == workspace.id,
            )
            .order_by(IntegrationContextGroupMember.integration_resource_id)
        )
        for group_id, resource_id in rows:
            member_ids[group_id].append(resource_id)
    ids_by_target = [
        [target.integration_resource_id]
        if target.integration_resource_id is not None
        else member_ids[target.context_group_id]
        for target in targets
    ]
    resource_ids = {resource_id for ids in ids_by_target for resource_id in ids}
    if not resource_ids:
        return [[] for _target in targets]
    rows = await db.execute(
        select(IntegrationResource, IntegrationConnection)
        .join(IntegrationConnection, IntegrationConnection.id == IntegrationResource.connection_id)
        .where(IntegrationResource.id.in_(resource_ids))
    )
    by_id = {resource.id: (resource, connection) for resource, connection in rows}
    return [[by_id[item] for item in ids if item in by_id] for ids in ids_by_target]


def is_connection_visible(
    connection: IntegrationConnection, *, actor: User, workspace: Workspace
) -> bool:
    """Checks whether the workspace or the actor owns the connection."""
    return connection.owner_workspace_id == workspace.id or connection.owner_user_id == actor.id


def visible_connection_condition(*, user_id: UUID, workspace_id: UUID) -> ColumnElement[bool]:
    """Returns the SQL form of `is_connection_visible`."""
    return or_(
        IntegrationConnection.owner_workspace_id == workspace_id,
        IntegrationConnection.owner_user_id == user_id,
    )


def bound_resource_types(bindings: Collection[IntegrationBinding]) -> set[tuple[str, str]]:
    """Returns each provider and resource type pair that the bindings accept."""
    return {
        (provider_key, resource_type)
        for binding in bindings
        for provider_key in binding.provider_keys
        for resource_type in binding.resource_types
    }


async def load_workspace_group(
    db: AsyncSession,
    *,
    group_id: UUID,
    workspace: Workspace,
    for_update: bool = False,
) -> IntegrationContextGroup:
    statement = (
        select(IntegrationContextGroup)
        .options(
            selectinload(IntegrationContextGroup.members).selectinload(
                IntegrationContextGroupMember.resource
            )
        )
        .where(
            IntegrationContextGroup.id == group_id,
            IntegrationContextGroup.workspace_id == workspace.id,
            IntegrationContextGroup.deleted.is_(False),
        )
    )
    if for_update:
        statement = statement.with_for_update()
    group = await db.scalar(statement)
    if group is None:
        raise NotFoundError(
            "Context group not found",
            resource_type="integration_context_group",
            resource_id=str(group_id),
        )
    return group


async def load_workspace_resources(
    db: AsyncSession,
    *,
    resource_ids: Collection[UUID],
    actor: User,
    workspace: Workspace,
) -> list[IntegrationResource]:
    unique_ids = set(resource_ids)
    if not unique_ids:
        return []
    ownership = IntegrationConnection.owner_workspace_id == workspace.id
    if workspace.is_personal:
        ownership = or_(ownership, IntegrationConnection.owner_user_id == actor.id)
    resources = (
        await db.scalars(
            select(IntegrationResource)
            .join(
                IntegrationConnection,
                IntegrationConnection.id == IntegrationResource.connection_id,
            )
            .where(
                IntegrationResource.id.in_(unique_ids),
                IntegrationResource.deleted.is_(False),
                IntegrationConnection.deleted.is_(False),
                ownership,
            )
        )
    ).all()
    if {resource.id for resource in resources} != unique_ids:
        raise AppValidationError(
            "Resources must be available to Context Groups in the current workspace",
            field="resource_ids",
        )
    return sorted(resources, key=lambda resource: str(resource.id))


async def reload_group_read(
    db: AsyncSession,
    *,
    group_id: UUID,
    workspace: Workspace,
) -> ContextGroupRead:
    group = await load_workspace_group(db, group_id=group_id, workspace=workspace)
    return ContextGroupRead.from_group(group)


def context_group_conflict(exc: Exception) -> ConflictError | None:
    if CONTEXT_GROUP_NAME_UNIQUE_CONSTRAINT in str(exc):
        return ConflictError(
            "A context group with this name already exists in the workspace",
            conflicting_resource="integration_context_group",
        )
    orig = getattr(exc, "orig", None)
    diag = getattr(orig, "diag", None)
    if getattr(diag, "constraint_name", None) == CONTEXT_GROUP_NAME_UNIQUE_CONSTRAINT:
        return ConflictError(
            "A context group with this name already exists in the workspace",
            conflicting_resource="integration_context_group",
        )
    return None
