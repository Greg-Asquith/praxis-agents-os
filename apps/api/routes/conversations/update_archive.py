# apps/api/routes/conversations/update_archive.py

"""Updates the owner's archive setting for a conversation."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, require_read
from models.workspace import Workspace, WorkspaceMembership
from services.conversations.schemas import ConversationArchiveRequest
from services.conversations.update_archive import update_conversation_archive

router = APIRouter()


@router.put("/{conversation_id}/archive", status_code=204)
async def update_archive(
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: Annotated[tuple[Workspace, WorkspaceMembership], Depends(require_read)],
    conversation_id: UUID,
    payload: ConversationArchiveRequest,
) -> None:
    workspace, _membership = workspace_context
    await update_conversation_archive(
        db,
        actor=actor,
        workspace=workspace,
        conversation_id=conversation_id,
        archived=payload.archived,
    )
