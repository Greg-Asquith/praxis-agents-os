# apps/api/services/conversations/update_archive.py

"""Archives or restores an owned chat without changing its audience."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.conversation import CONVERSATION_SOURCE_DELEGATED
from models.user import User
from models.workspace import Workspace
from services.conversations.utils import get_conversation_for_actor


async def update_conversation_archive(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    conversation_id: UUID,
    archived: bool,
) -> None:
    conversation = await get_conversation_for_actor(
        db, actor=actor, workspace=workspace, conversation_id=conversation_id, lock=True
    )
    if conversation.source == CONVERSATION_SOURCE_DELEGATED:
        raise AppValidationError("Archive the parent conversation instead.", field="archived")
    conversation.status = "archived" if archived else "active"
    await db.flush()
