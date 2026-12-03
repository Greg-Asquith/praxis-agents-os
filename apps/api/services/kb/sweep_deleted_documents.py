# apps/api/services/kb/sweep_deleted_documents.py

"""Hard-delete expired knowledge-base tombstones."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from core.settings import settings
from models.kb import KBDocument, KBIntegrationSourceExclusion
from services.kb.domain import KB_SOURCE_INTEGRATION

_SWEEP_BATCH_SIZE = 100


async def sweep_deleted_kb_documents(
    db: AsyncSession,
    *,
    now: datetime | None = None,
) -> int:
    """Deletes one bounded batch whose retention window has elapsed.

    Each integration document leaves an exclusion behind, so a synced container doesn't
    import the source again after its tombstone is gone.
    """
    now_utc = now or datetime.now(UTC)
    cutoff = now_utc - timedelta(days=settings.KB_DELETED_RETENTION_DAYS)
    documents = (
        await db.scalars(
            select(KBDocument)
            .where(
                KBDocument.scope == "workspace",
                KBDocument.deleted.is_(True),
                KBDocument.deleted_at.is_not(None),
                KBDocument.deleted_at < cutoff,
            )
            .order_by(KBDocument.deleted_at, KBDocument.id)
            .limit(_SWEEP_BATCH_SIZE)
            .with_for_update(skip_locked=True)
        )
    ).all()
    exclusions = [
        {
            "workspace_id": document.workspace_id,
            "integration_resource_id": document.integration_resource_id,
            "user_id": document.created_by_user_id,
            "external_id": document.external_id,
        }
        for document in documents
        if document.source_type == KB_SOURCE_INTEGRATION
        and document.integration_resource_id is not None
        and document.created_by_user_id is not None
    ]
    if exclusions:
        await db.execute(
            insert(KBIntegrationSourceExclusion).values(exclusions).on_conflict_do_nothing()
        )
    for document in documents:
        await db.delete(document)
    return len(documents)
