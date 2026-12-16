# apps/api/services/integrations/context/add_agent_selected_context.py

"""Add the accounts an agent selects to a conversation, without changing a person's choice."""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError, ConflictError
from models.integration_context import ActiveContextSelection
from models.user import User
from models.workspace import Workspace
from services.audit_events import AuditAction, AuditResourceType, record_workspace_audit_event
from services.integrations.context.domain import IntegrationBinding, ResolvedActiveContext
from services.integrations.context.get_active_context_selection import (
    get_active_context_selection,
)
from services.integrations.context.resolve_active_context import resolve_active_context_targets
from services.integrations.context.schemas import (
    MAX_ACTIVE_CONTEXT_TARGETS,
    ActiveContextSelectionValue,
    ActiveContextTargets,
)
from services.integrations.context.utils import (
    bound_resource_types,
    context_unavailable_reason,
    is_connection_visible,
    load_target_resources,
    validate_active_context_targets,
)
from services.integrations.manifest import provider_label
from services.workspaces.utils import READ_ROLES, require_workspace_role


async def add_agent_selected_context(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    conversation_id: UUID,
    run_id: UUID,
    targets: ActiveContextTargets,
    bindings: Collection[IntegrationBinding],
) -> ResolvedActiveContext:
    """Adds targets for providers with nothing selected, and returns only what it added.

    Holds the conversation's row lock until the caller commits, so a choice the person makes
    at the same time lands before or after this one, never between its checks and its write.

    Args:
        bindings: The account bindings of the agent's tools.

    Raises:
        ConflictError: If a target's provider already has a selection, available or not.
        AppValidationError: If a target can't be used now, or the selection would be too large.
        NotFoundError: If a target isn't visible to the actor in this workspace.
    """
    await require_workspace_role(
        db, actor=actor, workspace_id=workspace.id, allowed_roles=READ_ROLES
    )
    # Import lazily to avoid a cycle between runtime setup and conversation streaming.
    from services.conversations.utils import get_conversation_for_actor

    conversation = await get_conversation_for_actor(
        db, actor=actor, workspace=workspace, conversation_id=conversation_id, lock=True
    )
    saved = [
        ActiveContextSelectionValue.from_selection(row)
        for row in await get_active_context_selection(
            db, actor=actor, workspace=workspace, conversation_id=conversation.id
        )
    ]
    await validate_active_context_targets(db, targets=targets, actor=actor, workspace=workspace)

    selected = await load_target_resources(db, targets=saved, workspace=workspace)
    requested = await load_target_resources(db, targets=targets.targets, workspace=workspace)
    requested_providers = {
        connection.provider_key for resources in requested for _resource, connection in resources
    }
    for resource, connection in (pair for resources in selected for pair in resources):
        if connection.provider_key in requested_providers:
            name = (
                resource.display_name
                if is_connection_visible(connection, actor=actor, workspace=workspace)
                else "An account"
            )
            raise ConflictError(
                f"{name} is already selected for {provider_label(connection.provider_key)}, and "
                "only the person can change that. To use a different account, ask them to change "
                "it in the context picker. A change they make applies from their next message.",
                conflicting_resource="active_context_selection",
            )

    resource_ids = {
        resource.id for resources in (*selected, *requested) for resource, _ in resources
    }
    if max(len(saved) + len(targets.targets), len(resource_ids)) > MAX_ACTIVE_CONTEXT_TARGETS:
        raise AppValidationError(
            f"A conversation can have up to {MAX_ACTIVE_CONTEXT_TARGETS} accounts selected. "
            "Select fewer, or ask the person to clear some in the context picker.",
            field="targets",
        )

    bound = bound_resource_types(bindings)
    for target, resources in zip(targets.targets, requested, strict=True):
        usable = {
            (connection.provider_key, resource.resource_type)
            for resource, connection in resources
            if is_connection_visible(connection, actor=actor, workspace=workspace)
            and context_unavailable_reason(resource, connection) is None
        }
        if usable.isdisjoint(bound):
            target_id = target.integration_resource_id or target.context_group_id
            raise AppValidationError(
                f"None of your tools can use {target_id}."
                if usable
                else f"{target_id} isn't available right now. The person can check it on the "
                "Integrations page.",
                field="targets",
            )

    db.add_all(
        ActiveContextSelection(
            conversation_id=conversation.id,
            workspace_id=workspace.id,
            integration_resource_id=target.integration_resource_id,
            context_group_id=target.context_group_id,
        )
        for target in targets.targets
    )
    await db.flush()
    await record_workspace_audit_event(
        db,
        request=None,
        workspace_id=workspace.id,
        action=AuditAction.UPDATE,
        resource_type=AuditResourceType.ACTIVE_CONTEXT_SELECTION,
        resource_id=conversation.id,
        actor=actor,
        details={
            "conversation_id": conversation.id,
            "targets": targets.model_dump(mode="json")["targets"],
            "source": "agent",
            "run_id": run_id,
        },
    )
    return await resolve_active_context_targets(
        db,
        selections=targets.targets,
        user=actor,
        workspace=workspace,
        source="conversation",
    )
