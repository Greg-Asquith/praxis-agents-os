# apps/api/services/datasets/sweep_expired_datasets.py

"""Deletes datasets that expired, were replaced, or belong to a deleted conversation."""

import logging
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.conversation import Conversation
from models.conversation_dataset import ConversationDataset
from services.datasets.utils import dataset_storage_ref
from services.storage.factory import get_storage_provider

logger = logging.getLogger(__name__)
_SWEEP_BATCH_SIZE = 100


async def sweep_expired_datasets(db: AsyncSession, *, now: datetime) -> int:
    """Deletes one batch of datasets and returns how many it deleted.

    A dataset whose object can't be deleted keeps its row, so a later sweep tries again.
    """
    datasets = await db.scalars(
        select(ConversationDataset)
        .join(Conversation, Conversation.id == ConversationDataset.conversation_id)
        .where(or_(ConversationDataset.expires_at <= now, Conversation.deleted.is_(True)))
        .order_by(ConversationDataset.expires_at, ConversationDataset.id)
        .limit(_SWEEP_BATCH_SIZE)
        .with_for_update(of=ConversationDataset, skip_locked=True)
    )
    provider = get_storage_provider()
    deleted = 0
    for dataset in datasets.all():
        try:
            await provider.delete_object(dataset_storage_ref(dataset))
        except Exception:
            logger.warning(
                "Failed to delete an expired dataset's object",
                extra={"dataset_id": str(dataset.id), "storage_key": dataset.storage_key},
                exc_info=True,
            )
            continue
        await db.delete(dataset)
        deleted += 1
    await db.flush()
    return deleted
