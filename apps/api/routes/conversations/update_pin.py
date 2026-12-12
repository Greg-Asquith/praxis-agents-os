# apps/api/routes/conversations/update_pin.py

"""Updates the reader's pin setting for a conversation."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, require_read
from models.workspace import Workspace, WorkspaceMembership
from services.conversations.schemas import ConversationPinRequest
from services.conversations.update_pin import update_conversation_pin

router = APIRouter()


@router.put("/{conversation_id}/pin", status_code=204)
async def update_pin(
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: Annotated[tuple[Workspace, WorkspaceMembership], Depends(require_read)],
    conversation_id: UUID,
    payload: ConversationPinRequest,
) -> None:
    workspace, _membership = workspace_context
    await update_conversation_pin(
        db,
        actor=actor,
        workspace=workspace,
        conversation_id=conversation_id,
        pinned=payload.pinned,
    )
