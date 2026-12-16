# apps/api/integrations/google_ads/operations/video_declarations.py

"""What earlier video uploads told Google about AI, read from the workspace's audit record."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.audit_event import AuditEvent

from .upload_media import VIDEO_UPLOAD_GROUP


async def declared_with_ai(
    db: AsyncSession, *, workspace_id: UUID, customer_id: str, upload_ids: Sequence[str]
) -> dict[str, bool]:
    """Maps each upload this workspace sent to its declaration, which Google doesn't return.

    A checkpoint names the upload; the pending row it points to holds the declaration.
    """
    if not upload_ids:
        return {}
    in_account = (
        AuditEvent.workspace_id == workspace_id,
        AuditEvent.tool_provider == "google_ads",
        AuditEvent.details["external_id"].astext == customer_id,
    )
    named = await db.execute(
        select(
            AuditEvent.details["related_event_id"].astext, AuditEvent.details["checkpoints"]
        ).where(
            *in_account,
            or_(
                *(
                    AuditEvent.details.contains(
                        {"checkpoints": [{"references": {"video_upload_id": upload_id}}]}
                    )
                    for upload_id in upload_ids
                )
            ),
        )
    )
    sent = {
        upload_id: (UUID(write_id), checkpoint["intent_index"])
        for write_id, checkpoints in named
        for checkpoint in checkpoints
        if (upload_id := checkpoint["references"].get("video_upload_id")) in upload_ids
    }
    writes = await db.execute(
        select(AuditEvent.id, AuditEvent.details["operation_detail"]["intent_groups"]).where(
            *in_account, AuditEvent.id.in_({write_id for write_id, _index in sent.values()})
        )
    )
    videos = {
        write_id: group["items"]
        for write_id, groups in writes
        for group in groups
        if group["key"] == VIDEO_UPLOAD_GROUP
    }
    return {
        upload_id: videos[write_id][index]["fields"].get("made_with_ai") is True
        for upload_id, (write_id, index) in sent.items()
        if write_id in videos
    }
