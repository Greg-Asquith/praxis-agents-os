# apps/api/services/audit_events/get_event.py

"""Read a workspace-scoped audit event."""

from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import NotFoundError
from models.agent_run import AgentRun
from models.conversation import Conversation
from models.user import User
from models.workspace import Workspace
from services.audit_events.queries import get_audit_event as query_audit_event
from services.audit_events.schemas import AuditEventRead


async def get_audit_event_for_workspace(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    event_id: UUID,
) -> AuditEventRead:
    event = await query_audit_event(db, event_id=event_id, workspace_id=workspace.id)
    if event is None:
        raise NotFoundError(
            "Audit event not found",
            resource_type="audit_event",
            resource_id=str(event_id),
        )

    return AuditEventRead.from_event(event).model_copy(
        update={
            "conversation_id": await _readable_run_conversation_id(
                db, actor=actor, workspace=workspace, run_id=event.audit_rollup_run_id
            )
        }
    )


async def _readable_run_conversation_id(
    db: AsyncSession, *, actor: User, workspace: Workspace, run_id: str | None
) -> UUID | None:
    """Return the run's conversation only when the reader could open it."""
    # Imported here because the conversations package imports this one.
    from services.conversations.utils import shared_conversation_predicate

    try:
        parsed_run_id = UUID(run_id or "")
    except ValueError:
        return None
    return await db.scalar(
        select(Conversation.id)
        .join(AgentRun, AgentRun.conversation_id == Conversation.id)
        .where(
            AgentRun.id == parsed_run_id,
            AgentRun.workspace_id == workspace.id,
            Conversation.workspace_id == workspace.id,
            Conversation.deleted.is_(False),
            or_(Conversation.user_id == actor.id, shared_conversation_predicate(workspace)),
        )
    )
