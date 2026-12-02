# apps/api/services/integrations/context/resolve_default_context.py

"""Resolve the default active context for the person starting a conversation."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.integration_context import IntegrationContextGroup
from models.integrations import IntegrationConnection, IntegrationResource
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.integrations.context.schemas import (
    ActiveContextSelectionValue,
    ActiveContextTargets,
    DefaultContextTarget,
    DefaultContextTargets,
    PersonalProviderTarget,
    default_target_identity,
)
from services.integrations.context.utils import (
    context_unavailable_reason,
    usable_resource_conditions,
)
from services.integrations.domain import CONNECTION_STATUS_ACTIVE
from services.integrations.manifest import PROVIDER_MANIFESTS

logger = logging.getLogger(__name__)

# Reasons nobody can fix by re-enabling a resource or reconnecting an account.
_STALE_REASONS = frozenset({"resource_removed", "connection_revoked"})


@dataclass(frozen=True)
class ResolvedDefaultContext:
    saved: DefaultContextTargets = field(default_factory=lambda: DefaultContextTargets(targets=[]))
    targets: ActiveContextTargets = field(default_factory=lambda: ActiveContextTargets(targets=[]))
    missing_provider_keys: tuple[str, ...] = ()
    stale_targets: tuple[DefaultContextTarget, ...] = ()
    from_member_default: bool = False


async def resolve_default_context_targets(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    targets: DefaultContextTargets | None = None,
) -> ResolvedDefaultContext:
    """Resolves a default into concrete targets for the actor, dropping stale ones.

    A personal provider becomes the first usable resource on the actor's own connection
    for it, and never reads another person's connection. Nothing here raises for a stale
    target.

    Args:
        targets: The saved targets to resolve. Default: the actor's own default in a team
            workspace when they saved one, otherwise the workspace's saved default.
    """
    from_member_default = False
    if targets is not None:
        saved = targets
    elif (
        member_default := await _load_member_default(db, actor=actor, workspace=workspace)
    ) is not None:
        saved = member_default
        from_member_default = True
    else:
        saved = load_workspace_default(workspace)
    if not saved.targets:
        return ResolvedDefaultContext(saved=saved, from_member_default=from_member_default)

    values = [
        ActiveContextSelectionValue(target)
        for target in saved.targets
        if not isinstance(target, PersonalProviderTarget)
    ]
    resources = await _load_resources(
        db,
        resource_ids=[
            resource_id for value in values if (resource_id := value.integration_resource_id)
        ],
        actor=actor,
        workspace=workspace,
    )
    live_group_ids = await _load_live_group_ids(
        db,
        group_ids=[group_id for value in values if (group_id := value.context_group_id)],
        workspace=workspace,
    )

    resolved: dict[tuple[str, str], ActiveContextSelectionValue] = {}
    missing: list[str] = []
    stale: list[DefaultContextTarget] = []
    for target in saved.targets:
        if isinstance(target, PersonalProviderTarget):
            if not _is_personal_provider(target.provider_key):
                stale.append(target)
                continue
            resource_id = await _first_personal_resource_id(
                db, provider_key=target.provider_key, actor=actor
            )
            if resource_id is None:
                missing.append(target.provider_key)
                continue
            value = ActiveContextSelectionValue.for_resource(resource_id)
        else:
            value = ActiveContextSelectionValue(target)
            state = _target_state(value, resources=resources, live_group_ids=live_group_ids)
            if state == "stale":
                stale.append(target)
            if state != "usable":
                continue
        resolved[default_target_identity(value.root)] = value

    return ResolvedDefaultContext(
        saved=saved,
        targets=ActiveContextTargets(targets=list(resolved.values())),
        missing_provider_keys=tuple(missing),
        stale_targets=tuple(stale),
        from_member_default=from_member_default,
    )


async def _load_member_default(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
) -> DefaultContextTargets | None:
    """Returns the actor's own saved default, or `None` to follow the workspace default."""
    if workspace.is_personal:
        return None
    value = await db.scalar(
        select(WorkspaceMembership.default_active_context).where(
            WorkspaceMembership.workspace_id == workspace.id,
            WorkspaceMembership.user_id == actor.id,
            WorkspaceMembership.deleted.is_(False),
        )
    )
    if value is None:
        return None
    try:
        member_targets = ActiveContextTargets.model_validate(value)
        return DefaultContextTargets(targets=[target.root for target in member_targets.targets])
    except (ValidationError, TypeError, ValueError):
        logger.warning(
            "Ignoring malformed member default active context",
            extra={"workspace_id": str(workspace.id)},
        )
        return None


def load_workspace_default(workspace: Workspace) -> DefaultContextTargets:
    """Returns the workspace's saved default, or no targets when it's unset or malformed."""
    if workspace.default_active_context is None:
        return DefaultContextTargets(targets=[])
    try:
        return DefaultContextTargets.model_validate(workspace.default_active_context)
    except (ValidationError, TypeError, ValueError):
        logger.warning(
            "Ignoring malformed workspace default active context",
            extra={"workspace_id": str(workspace.id)},
        )
        return DefaultContextTargets(targets=[])


def _is_personal_provider(provider_key: str) -> bool:
    manifest = PROVIDER_MANIFESTS.get(provider_key)
    return manifest is not None and manifest.owner_scope == "user"


def _target_state(
    value: ActiveContextSelectionValue,
    *,
    resources: dict[UUID, tuple[IntegrationResource, IntegrationConnection]],
    live_group_ids: set[UUID],
) -> str:
    """Returns `usable`, `unavailable` (someone can fix it), or `stale` (nobody can)."""
    if value.context_group_id is not None:
        return "usable" if value.context_group_id in live_group_ids else "stale"
    pair = resources.get(value.integration_resource_id) if value.integration_resource_id else None
    if pair is None:
        return "stale"
    reason = context_unavailable_reason(*pair)
    if reason is None:
        return "usable"
    return "stale" if reason in _STALE_REASONS else "unavailable"


async def _load_resources(
    db: AsyncSession,
    *,
    resource_ids: Sequence[UUID],
    actor: User,
    workspace: Workspace,
) -> dict[UUID, tuple[IntegrationResource, IntegrationConnection]]:
    if not resource_ids:
        return {}
    rows = (
        await db.execute(
            select(IntegrationResource, IntegrationConnection)
            .join(
                IntegrationConnection,
                IntegrationConnection.id == IntegrationResource.connection_id,
            )
            .where(
                IntegrationResource.id.in_(set(resource_ids)),
                or_(
                    IntegrationConnection.owner_workspace_id == workspace.id,
                    IntegrationConnection.owner_user_id == actor.id,
                ),
            )
        )
    ).all()
    return {resource.id: (resource, connection) for resource, connection in rows}


async def _load_live_group_ids(
    db: AsyncSession,
    *,
    group_ids: Sequence[UUID],
    workspace: Workspace,
) -> set[UUID]:
    if not group_ids:
        return set()
    return set(
        await db.scalars(
            select(IntegrationContextGroup.id).where(
                IntegrationContextGroup.id.in_(set(group_ids)),
                IntegrationContextGroup.workspace_id == workspace.id,
                IntegrationContextGroup.deleted.is_(False),
            )
        )
    )


async def _first_personal_resource_id(
    db: AsyncSession,
    *,
    provider_key: str,
    actor: User,
) -> UUID | None:
    return await db.scalar(
        select(IntegrationResource.id)
        .join(
            IntegrationConnection,
            IntegrationConnection.id == IntegrationResource.connection_id,
        )
        .where(
            IntegrationConnection.provider_key == provider_key,
            IntegrationConnection.owner_user_id == actor.id,
            *usable_resource_conditions(),
        )
        .order_by(
            # False sorts first, so active connections come before degraded ones.
            IntegrationConnection.status != CONNECTION_STATUS_ACTIVE,
            IntegrationConnection.created_at,
            IntegrationResource.display_name,
            IntegrationResource.id,
        )
        .limit(1)
    )
