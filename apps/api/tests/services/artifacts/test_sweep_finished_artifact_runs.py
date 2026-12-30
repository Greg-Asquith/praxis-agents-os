# apps/api/tests/services/artifacts/test_sweep_finished_artifact_runs.py

"""The sweep ends an approval nobody answered, and removes what an ended Artifact run left."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.agent import Agent
from models.agent_run import AgentRun
from models.conversation import Conversation, ConversationMessage
from services.artifacts.widgets.sweep_finished_artifact_runs import (
    ARTIFACT_RUN_RETENTION,
    sweep_finished_artifact_runs,
)
from tests.factories import build_conversation, build_user, build_workspace


async def test_removes_only_artifact_runs_that_ended_before_the_retention_period(
    db_session: AsyncSession,
) -> None:
    user = build_user(email=f"sweep-{uuid4().hex}@example.com")
    workspace = build_workspace(slug=f"sweep-{uuid4().hex[:8]}")
    db_session.add_all([user, workspace])
    await db_session.flush()
    agent = Agent(
        name="Reporter",
        slug=f"reporter-{uuid4().hex[:8]}",
        instructions="Report.",
        workspace_id=workspace.id,
        created_by=user.id,
    )
    db_session.add(agent)
    await db_session.flush()
    long_ago = datetime.now(UTC) - ARTIFACT_RUN_RETENTION - timedelta(hours=1)
    conversations = {}
    for name, source, status, ended in (
        ("ended", "artifact", "completed", long_ago),
        ("recent", "artifact", "failed", datetime.now(UTC)),
        ("waiting", "artifact", "awaiting_approval", None),
        ("unanswered", "artifact", "awaiting_approval", None),
        ("chat", "direct", "completed", long_ago),
    ):
        conversation = build_conversation(
            user=user, workspace=workspace, source=source, created_at=long_ago
        )
        db_session.add(conversation)
        await db_session.flush()
        db_session.add_all(
            [
                AgentRun(
                    conversation_id=conversation.id,
                    agent_id=agent.id,
                    workspace_id=workspace.id,
                    user_id=user.id,
                    trigger="artifact" if source == "artifact" else "interactive",
                    status=status,
                    created_at=datetime.now(UTC) if name == "unanswered" else long_ago,
                    completed_at=ended,
                    approval_expires_at=long_ago if name == "unanswered" else None,
                ),
                ConversationMessage(
                    conversation_id=conversation.id,
                    workspace_id=workspace.id,
                    sequence=1,
                    role="user",
                    parts=[],
                ),
            ]
        )
        conversations[name] = conversation.id
    await db_session.flush()

    await sweep_finished_artifact_runs(db_session)

    left = await db_session.scalars(
        select(Conversation.id).where(Conversation.workspace_id == workspace.id)
    )
    kept = ("recent", "waiting", "unanswered", "chat")
    assert set(left.all()) == {conversations[name] for name in kept}
    # A change nobody approved in time is cancelled, and stays a day like any ended run.
    statuses = dict(
        (
            await db_session.execute(
                select(AgentRun.conversation_id, AgentRun.status).where(
                    AgentRun.workspace_id == workspace.id
                )
            )
        ).all()
    )
    assert statuses[conversations["unanswered"]] == "cancelled"
    assert statuses[conversations["waiting"]] == "awaiting_approval"
    orphans = await db_session.scalars(
        select(ConversationMessage.id).where(
            ConversationMessage.conversation_id == conversations["ended"]
        )
    )
    assert orphans.all() == []
