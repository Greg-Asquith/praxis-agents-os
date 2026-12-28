# apps/api/services/artifacts/widgets/sweep_finished_artifact_runs.py

"""Deletes the hidden conversation of each Artifact run that has ended."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.agent_run import AgentRun
from models.conversation import CONVERSATION_SOURCE_ARTIFACT, Conversation, ConversationMessage
from services.agent_runs.domain import TERMINAL_RUN_STATUSES

# Long enough to look into a read that failed. The tool's audit record stays after this.
ARTIFACT_RUN_RETENTION = timedelta(hours=24)


async def sweep_finished_artifact_runs(db: AsyncSession) -> None:
    """Keeps a conversation while its run is open or ended within the retention period."""
    cutoff = datetime.now(UTC) - ARTIFACT_RUN_RETENTION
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
