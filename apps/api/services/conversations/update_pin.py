# apps/api/services/conversations/update_pin.py

"""Pins or unpins a readable chat for one workspace member."""

from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.conversation import (
    CONVERSATION_SOURCE_DELEGATED,
    CONVERSATION_STATUS_ARCHIVED,
    ConversationPin,
)
from models.user import User
from models.workspace import Workspace
from services.conversations.utils import get_conversation_for_read


async def update_conversation_pin(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    conversation_id: UUID,
    pinned: bool,
) -> None:
    conversation, _membership = await get_conversation_for_read(
        db, actor=actor, workspace=workspace, conversation_id=conversation_id
    )
    if conversation.source == CONVERSATION_SOURCE_DELEGATED:
        raise AppValidationError("Pin the parent conversation instead.", field="pinned")
    if pinned:
        if conversation.user_id == actor.id and conversation.status == CONVERSATION_STATUS_ARCHIVED:
            raise AppValidationError("Restore the chat before pinning it.", field="pinned")
        await db.execute(
            insert(ConversationPin)
            .values(workspace_id=workspace.id, user_id=actor.id, conversation_id=conversation.id)
            .on_conflict_do_nothing()
        )
    else:
        await db.execute(
            delete(ConversationPin).where(
                ConversationPin.workspace_id == workspace.id,
                ConversationPin.user_id == actor.id,
                ConversationPin.conversation_id == conversation.id,
            )
        )
