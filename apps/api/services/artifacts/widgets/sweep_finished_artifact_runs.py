# apps/api/services/artifacts/widgets/sweep_finished_artifact_runs.py

"""Ends each Artifact run whose approval ran out, and deletes what ended runs left."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.agent_run import AgentRun
from models.conversation import CONVERSATION_SOURCE_ARTIFACT, Conversation, ConversationMessage
from services.agent_runs.domain import (
    RUN_STATUS_AWAITING_APPROVAL,
    RUN_STATUS_CANCELLED,
    RUN_TRIGGER_ARTIFACT,
    TERMINAL_RUN_STATUSES,
)
from services.agent_runs.settle_run_family import lock_run_family, settle_run_family

# Long enough to look into a read that failed. The tool's audit record stays after this.
ARTIFACT_RUN_RETENTION = timedelta(hours=24)


async def sweep_finished_artifact_runs(db: AsyncSession) -> None:
    """Keeps a conversation while its run is open or ended within the retention period.

    A change nobody approved in time is cancelled first, so a closed tab leaves nothing waiting.
    """
    now = datetime.now(UTC)
    unanswered = await db.scalars(
        select(AgentRun.id).where(
            AgentRun.trigger == RUN_TRIGGER_ARTIFACT,
            AgentRun.status == RUN_STATUS_AWAITING_APPROVAL,
            AgentRun.approval_expires_at <= now,
        )
    )
    for run_id in unanswered.all():
        # Read again under the lock: the person may have approved since the list was read.
        family = await lock_run_family(db, run_id=run_id)
        if (
            family
            and family[0].status == RUN_STATUS_AWAITING_APPROVAL
            and family[0].approval_expires_at is not None
            and family[0].approval_expires_at <= now
        ):
            await settle_run_family(db, run_id=run_id, status=RUN_STATUS_CANCELLED)
    cutoff = now - ARTIFACT_RUN_RETENTION
    still_needed = (
        select(AgentRun.id)
        .where(
            AgentRun.conversation_id == Conversation.id,
            or_(
                AgentRun.status.notin_(TERMINAL_RUN_STATUSES),
                func.coalesce(AgentRun.completed_at, AgentRun.created_at) > cutoff,
            ),
        )
        .exists()
    )
    finished = select(Conversation.id).where(
        Conversation.source == CONVERSATION_SOURCE_ARTIFACT,
        Conversation.created_at < cutoff,
        ~still_needed,
    )
    # Messages first: their foreign key doesn't cascade. Runs go with the conversation.
    for table, column in (
        (ConversationMessage, ConversationMessage.conversation_id),
        (Conversation, Conversation.id),
    ):
        await db.execute(
            delete(table).where(column.in_(finished)).execution_options(synchronize_session=False)
        )
