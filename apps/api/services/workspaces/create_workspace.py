# apps/api/services/workspaces/create_workspace.py

"""Create a team workspace for the authenticated user."""

from fastapi import Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import set_session_tenant_context
from core.exceptions.general import ConflictError
from custom.hooks import after_workspace_created
from models.user import User
from models.workspace import Workspace, WorkspaceMembership, WorkspaceRole
from services.audit_events import AuditAction, AuditResourceType
from services.audit_events.workspace_events import record_workspace_audit_event
from services.storage.enqueue_workspace_bucket_provisioning import (
    enqueue_workspace_bucket_provisioning,
)
from services.workspaces.schemas import WorkspaceCreateRead, WorkspaceCreateRequest, WorkspaceRead
from services.workspaces.utils import MANAGER_ROLES, require_workspace_role
from utils.slugify import slugify


async def create_workspace(
    db: AsyncSession,
    *,
    request: Request,
    actor: User,
    payload: WorkspaceCreateRequest,
) -> WorkspaceCreateRead:
    source_workspace_id = payload.copy_connections_from_workspace_id
    if source_workspace_id is not None:
        await require_workspace_role(
            db, actor=actor, workspace_id=source_workspace_id, allowed_roles=MANAGER_ROLES
        )
    base_slug = slugify(payload.slug or payload.name, max_length=100) or "workspace"
    workspace: Workspace | None = None
    slug_was_supplied = payload.slug is not None

    for counter in range(1, 11):
        candidate_slug = base_slug if counter == 1 else f"{base_slug}-{counter}"
        candidate = Workspace(
            slug=candidate_slug,
            name=payload.name,
            is_personal=False,
            status="active",
        )
        try:
            async with db.begin_nested():
                db.add(candidate)
                await db.flush([candidate])
        except IntegrityError as exc:
            if candidate in db:
                db.expunge(candidate)
            if slug_was_supplied:
                raise ConflictError(
                    "A workspace with that slug already exists",
                    conflicting_resource="workspace",
                ) from exc
            continue
        workspace = candidate
        break

    if workspace is None:
        raise ConflictError(
            "Could not generate a unique workspace slug",
            conflicting_resource="workspace",
        )

    membership = WorkspaceMembership(
        workspace_id=workspace.id,
        user_id=actor.id,
        role=WorkspaceRole.OWNER.value,
    )
    db.add(membership)
    await db.flush()
    # The request carries no workspace context yet, and agent inserts need it.
    await set_session_tenant_context(db, workspace_id=workspace.id)
    # The agents package imports workspace and auth services at module load.
    from services.agents.builtin import create_builtin_agent

    await create_builtin_agent(db, workspace=workspace, owner=actor)
    await after_workspace_created(db, workspace=workspace, actor=actor, request=request)

    await record_workspace_audit_event(
        db,
        request=request,
        workspace_id=workspace.id,
        action=AuditAction.CREATE,
        resource_type=AuditResourceType.WORKSPACE,
        resource_id=workspace.id,
        actor=actor,
        details={
            "slug": workspace.slug,
            "is_personal": False,
            "owner_membership_id": str(membership.id),
            "connections_copied_from_workspace_id": (
                str(source_workspace_id) if source_workspace_id else None
            ),
        },
    )
    await enqueue_workspace_bucket_provisioning(
        db,
        workspace_id=workspace.id,
        initiated_by_user_id=actor.id,
    )
    copied: list[str] = []
    not_copied: list[str] = []
    if source_workspace_id is not None:
        # The integrations package imports workspace services at module load.
        from services.integrations.connections import reuse_workspace_keys

        reused = await reuse_workspace_keys(
            db, actor=actor, workspace=workspace, source_workspace_id=source_workspace_id
        )
        copied, not_copied = reused.copied, reused.not_copied
    await db.refresh(workspace)
    read = WorkspaceRead.from_workspace(workspace, current_user_role=WorkspaceRole.OWNER)
    return WorkspaceCreateRead(
        **read.model_dump(), connections_copied=copied, connections_not_copied=not_copied
    )
