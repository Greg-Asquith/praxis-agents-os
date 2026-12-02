# apps/api/services/integrations/context/get_default_context.py

"""Read a workspace's default active context and what it gives the caller."""

from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User
from models.workspace import Workspace
from services.integrations.context.resolve_active_context import resolve_active_context_targets
from services.integrations.context.resolve_default_context import (
    resolve_default_context_targets,
)
from services.integrations.context.schemas import ActiveContextRead, DefaultContextRead
from services.workspaces.utils import READ_ROLES, require_workspace_role


async def get_default_context(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
) -> DefaultContextRead:
    """Returns the saved default, its targets resolved for the caller, and what no longer resolves."""
    await require_workspace_role(
        db,
        actor=actor,
        workspace_id=workspace.id,
        allowed_roles=READ_ROLES,
    )
    default = await resolve_default_context_targets(db, actor=actor, workspace=workspace)
    targets = default.targets.targets
    resolved = await resolve_active_context_targets(
        db,
        selections=targets,
        user=actor,
        workspace=workspace,
    )
    return DefaultContextRead(
        targets=default.saved.targets,
        resolved=ActiveContextRead.from_resolved(targets=targets, resolved=resolved),
        missing_provider_keys=list(default.missing_provider_keys),
        stale_targets=list(default.stale_targets),
    )
