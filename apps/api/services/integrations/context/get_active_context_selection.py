# apps/api/services/integrations/context/get_active_context_selection.py

"""Read one conversation's active integration context target set."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.integration_context import ActiveContextSelection
from models.user import User
from models.workspace import Workspace


async def get_active_context_selection(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    conversation_id: UUID,
    for_tool_card: bool = False,
) -> list[ActiveContextSelection]:
    """Returns the targets selected in the actor's conversation.

    for_tool_card also finds an Artifact run's conversation while its run waits for approval.
    """
    # Import lazily to avoid a cycle between runtime setup and conversation streaming.
    from services.conversations.utils import (
        get_conversation_for_actor,
        get_conversation_for_tool_card,
    )

    load = get_conversation_for_tool_card if for_tool_card else get_conversation_for_actor
    conversation = await load(
        db,
        actor=actor,
        workspace=workspace,
        conversation_id=conversation_id,
    )
    selections = list(
        await db.scalars(
            select(ActiveContextSelection)
            .where(
                ActiveContextSelection.conversation_id == conversation.id,
                ActiveContextSelection.workspace_id == workspace.id,
            )
            .execution_options(populate_existing=True)
        )
    )
    return sorted(
        selections,
        key=lambda selection: (
            "context_group" if selection.context_group_id is not None else "resource",
            str(selection.context_group_id or selection.integration_resource_id),
        ),
    )
