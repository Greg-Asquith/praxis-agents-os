# apps/api/services/integrations/context/set_default_context.py

"""Save the default active context that a workspace's new conversations start with."""

from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User
from models.workspace import Workspace
from services.audit_events import AuditAction, AuditResourceType, record_workspace_audit_event
from services.integrations.context.schemas import DefaultContextTargets
from services.integrations.context.utils import (
    default_context_audit_details,
    default_context_column_value,
    validate_default_context_targets,
)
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
    await validate_default_context_targets(db, targets=targets, actor=actor, workspace=workspace)

    previous = workspace.default_active_context
    value = default_context_column_value(targets)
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
            "default_active_context": default_context_audit_details(previous, value),
        },
    )
    return workspace
