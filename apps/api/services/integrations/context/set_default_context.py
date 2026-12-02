# apps/api/services/integrations/context/set_default_context.py

"""Save the default active context that a workspace's new conversations start with."""

from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.user import User
from models.workspace import Workspace
from services.audit_events import AuditAction, AuditResourceType, record_workspace_audit_event
from services.integrations.context.schemas import (
    ActiveContextSelectionValue,
    DefaultContextTargets,
    PersonalProviderTarget,
)
from services.integrations.context.utils import load_selection_group, load_workspace_resources
from services.integrations.manifest import PROVIDER_MANIFESTS
from services.workspaces.utils import MANAGER_ROLES, require_workspace_role


async def set_default_context(
    db: AsyncSession,
    *,
    request: Request | None,
    actor: User,
    workspace_id: UUID,
    targets: DefaultContextTargets,
) -> Workspace:
    """Validates and saves the workspace default, or clears it when there are no targets.

    Only owners and admins can save it. Writes a workspace audit event with the previous
    and new targets when the default changes.
    """
    workspace, _membership = await require_workspace_role(
        db,
        actor=actor,
        workspace_id=workspace_id,
        allowed_roles=MANAGER_ROLES,
    )
    await _validate_default_targets(db, targets=targets, actor=actor, workspace=workspace)

    previous = workspace.default_active_context
    value = targets.model_dump(mode="json") if targets.targets else None
    if value == previous:
        return workspace
    workspace.default_active_context = value
    await db.flush()
    await record_workspace_audit_event(
        db,
        request=request,
        workspace_id=workspace.id,
        action=AuditAction.UPDATE,
        resource_type=AuditResourceType.WORKSPACE,
        resource_id=workspace.id,
        actor=actor,
        details={
            "fields": ["default_active_context"],
            "default_active_context": {
                "previous": (previous or {}).get("targets", []),
                "value": (value or {}).get("targets", []),
            },
        },
    )
    return workspace


async def _validate_default_targets(
    db: AsyncSession,
    *,
    targets: DefaultContextTargets,
    actor: User,
    workspace: Workspace,
) -> None:
    resource_ids: list[UUID] = []
    for target in targets.targets:
        if isinstance(target, PersonalProviderTarget):
            _validate_personal_provider(target, workspace=workspace)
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
            field="targets",
        ) from exc


def _validate_personal_provider(target: PersonalProviderTarget, *, workspace: Workspace) -> None:
    if workspace.is_personal:
        raise AppValidationError(
            "Choose the exact accounts to use in a personal workspace",
            field="targets",
        )
    manifest = PROVIDER_MANIFESTS.get(target.provider_key)
    if manifest is None or manifest.owner_scope != "user":
        raise AppValidationError(
            "Only integrations each person connects themselves can be used this way",
            field="targets",
        )
