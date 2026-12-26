# apps/api/services/home/set_default_home_widgets.py

"""Saves the caller's Home widgets as the workspace default."""

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.user import User
from models.workspace import Workspace
from services.audit_events import AuditAction, AuditResourceType, record_workspace_audit_event
from services.home.list_home_widgets import list_home_widgets
from services.home.schemas import HomeWidgetsRead
from services.home.utils import get_visible_widgets, read_home_layout
from services.workspaces.utils import MANAGER_ROLES, require_workspace_role


async def set_default_home_widgets(
    db: AsyncSession, *, request: Request | None, actor: User, workspace: Workspace
) -> HomeWidgetsRead:
    """Sets what members see until they arrange their own Home. No widgets clears the default.

    Only owners and admins can save it. It is audited, because it decides which accounts the
    Home of each member who follows it reads, with that member's own access.
    """
    workspace, membership = await require_workspace_role(
        db, actor=actor, workspace_id=workspace.id, allowed_roles=MANAGER_ROLES
    )
    if workspace.is_personal:
        raise AppValidationError("A personal workspace has nobody to share a default with.")
    entries = read_home_layout(membership, workspace)
    widgets = await get_visible_widgets(
        db, workspace_id=workspace.id, artifact_ids=[entry.artifact_id for entry in entries]
    )
    # A switch's choice is what this person last looked at, so it stays theirs.
    value = [
        entry.model_dump(mode="json", exclude={"options"}, exclude_none=True)
        for entry in entries
        if entry.artifact_id in widgets
    ] or None
    previous = workspace.default_home_widgets
    if value != previous:
        workspace.default_home_widgets = value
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
                "fields": ["default_home_widgets"],
                "default_home_widgets": {"previous": previous or [], "value": value or []},
            },
        )
    return await list_home_widgets(db, actor=actor, workspace=workspace, membership=membership)
