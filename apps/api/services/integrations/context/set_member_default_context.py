# apps/api/services/integrations/context/set_member_default_context.py

"""Save or clear the caller's own default active context in a team workspace."""

from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.user import User
from models.workspace import Workspace
from services.audit_events import AuditAction, AuditResourceType, record_workspace_audit_event
from services.integrations.context.schemas import (
    MAX_DEFAULT_CONTEXT_TARGETS,
    ActiveContextTargets,
)
from services.integrations.context.utils import validate_active_context_targets
from services.workspaces.utils import READ_ROLES, require_workspace_role


async def set_member_default_context(
    db: AsyncSession,
    *,
    request: Request | None,
    actor: User,
    workspace_id: UUID,
    targets: ActiveContextTargets | None,
) -> Workspace:
    """Saves the caller's own default, or returns them to the workspace default with `None`.

    Acts on the caller's own membership only. An empty list is saved as "start with
    nothing". A member can save anything they could select by hand, including their own
    personal accounts.
    """
    workspace, membership = await require_workspace_role(
        db,
        actor=actor,
        workspace_id=workspace_id,
        allowed_roles=READ_ROLES,
    )
    if workspace.is_personal:
        raise AppValidationError(
            "A personal workspace has one default. Set it as the workspace default.",
            field="targets",
        )
    value = None
    if targets is not None:
        if len(targets.targets) > MAX_DEFAULT_CONTEXT_TARGETS:
            raise AppValidationError(
                f"Choose up to {MAX_DEFAULT_CONTEXT_TARGETS} groups or accounts",
                field="targets",
            )
        await validate_active_context_targets(db, targets=targets, actor=actor, workspace=workspace)
        value = targets.model_dump(mode="json")

    previous = membership.default_active_context
    if value == previous:
        return workspace
    membership.default_active_context = value
    await db.flush()
    await record_workspace_audit_event(
        db,
        request=request,
        workspace_id=workspace.id,
        action=AuditAction.UPDATE,
        resource_type=AuditResourceType.WORKSPACE_MEMBERSHIP,
        resource_id=membership.id,
        actor=actor,
        details={
            "fields": ["default_active_context"],
            "default_active_context": {
                "previous": None if previous is None else previous.get("targets", []),
                "value": None if value is None else value.get("targets", []),
            },
        },
    )
    return workspace
