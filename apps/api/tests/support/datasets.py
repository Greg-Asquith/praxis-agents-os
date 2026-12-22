# apps/api/tests/support/datasets.py

"""Conversations and saved rows for the dataset tests."""

from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from core.database import set_session_tenant_context
from models.conversation import Conversation
from models.conversation_dataset import ConversationDataset
from models.workspace import WorkspaceRole
from services.datasets.create_dataset import create_dataset
from tests.factories import (
    build_conversation,
    build_user,
    build_workspace,
    build_workspace_membership,
)


async def build_conversations(db: AsyncSession, count: int) -> list[Conversation]:
    """Adds conversations of one new workspace and makes it the session's tenant."""
    owner = build_user(email=f"datasets-{uuid4().hex[:8]}@example.com")
    workspace = build_workspace(slug=f"datasets-{uuid4().hex[:8]}", name="Datasets")
    db.add_all(
        [
            owner,
            workspace,
            build_workspace_membership(
                workspace_id=workspace.id, user_id=owner.id, role=WorkspaceRole.OWNER
            ),
        ]
    )
    await db.flush()
    await set_session_tenant_context(db, workspace_id=workspace.id, user_id=owner.id)
    conversations = [
        build_conversation(user=owner, workspace=workspace, title=f"Conversation {index}")
        for index in range(count)
    ]
    db.add_all(conversations)
    await db.flush()
    return conversations


async def save_dataset_rows(
    db: AsyncSession, conversation: Conversation, alias: str
) -> ConversationDataset:
    """Saves one row, whose `value` is the alias."""
    created = await create_dataset(
        db,
        workspace_id=conversation.workspace_id,
        conversation_id=conversation.id,
        run_id=None,
        tool_call_id=None,
        tool_name="save_dataset",
        rows=[{"id": 1, "value": alias}],
        alias=alias,
    )
    return created.dataset
