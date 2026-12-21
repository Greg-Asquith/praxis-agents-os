# apps/api/services/datasets/list_datasets.py

"""Lists the datasets of one conversation that haven't expired."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.conversation_dataset import ConversationDataset


async def list_conversation_datasets(
    db: AsyncSession,
    *,
    workspace_id: UUID,
    conversation_id: UUID,
    now: datetime | None = None,
) -> list[ConversationDataset]:
    """Returns a conversation's unexpired datasets, oldest first."""
    datasets = await db.scalars(
        select(ConversationDataset)
        .where(
            ConversationDataset.workspace_id == workspace_id,
            ConversationDataset.conversation_id == conversation_id,
            ConversationDataset.expires_at > (now or datetime.now(UTC)),
        )
        .order_by(ConversationDataset.created_at, ConversationDataset.id)
    )
    return list(datasets.all())
