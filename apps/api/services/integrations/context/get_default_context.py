# apps/api/services/integrations/context/get_default_context.py

"""Read the workspace default, the caller's own default, and what the caller gets."""

from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User
from models.workspace import Workspace
from services.integrations.context.resolve_active_context import resolve_active_context_targets
from services.integrations.context.resolve_default_context import (
    load_workspace_default,
    resolve_default_context_targets,
)
from services.integrations.context.schemas import (
    ActiveContextRead,
    ActiveContextSelectionValue,
    DefaultContextRead,
    PersonalProviderTarget,
)
from services.workspaces.utils import READ_ROLES, require_workspace_role


async def get_default_context(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
) -> DefaultContextRead:
    """Returns both saved defaults, the targets the caller gets, and what no longer resolves."""
    await require_workspace_role(
        db,
        actor=actor,
        workspace_id=workspace.id,
        allowed_roles=READ_ROLES,
    )
    default = await resolve_default_context_targets(db, actor=actor, workspace=workspace)
    workspace_default = default
    member_targets = None
    if default.from_member_default:
        workspace_default = await resolve_default_context_targets(
            db,
            actor=actor,
            workspace=workspace,
            targets=load_workspace_default(workspace),
        )
        member_targets = [
            ActiveContextSelectionValue(target)
            for target in default.saved.targets
            if not isinstance(target, PersonalProviderTarget)
        ]
    targets = default.targets.targets
    resolved = await resolve_active_context_targets(
        db,
        selections=targets,
        user=actor,
        workspace=workspace,
    )
    return DefaultContextRead(
        targets=workspace_default.saved.targets,
        member_targets=member_targets,
        source="member" if default.from_member_default else "workspace",
        resolved=ActiveContextRead.from_resolved(targets=targets, resolved=resolved),
        missing_provider_keys=list(default.missing_provider_keys),
        stale_targets=list(workspace_default.stale_targets),
    )
