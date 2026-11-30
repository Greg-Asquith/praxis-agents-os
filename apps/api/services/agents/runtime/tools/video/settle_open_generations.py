# apps/api/services/agents/runtime/tools/video/settle_open_generations.py

"""Settles a paid video call that its run left open, such as after a deploy or a cancel.

Only a call whose run has finished is settled, so a resumed tool call waiting on the
same clip is never raced. A clip the provider finished is saved as the File the call would
have made and metered once; anything else is marked failed.
"""

import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic_ai.exceptions import ToolFailed
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.settings import settings
from models.agent import Agent
from models.agent_run import AgentRun
from models.conversation import Conversation
from models.media_generation import MediaGeneration
from models.user import User
from services.agent_runs.domain import TERMINAL_RUN_STATUSES
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.envelope import build_run_envelope
from services.agents.runtime.sinks import NullSink
from services.agents.runtime.tools.video.generation import (
    TOOL_TIMEOUT_SECONDS,
    meter_clip,
    save_clip,
)
from services.media.generation import VideoGenerationError, video_backend
from services.media.media_generations import lock_media_generation, settle_media_generation
from services.workspaces.utils import get_active_membership

logger = logging.getLogger(__name__)

OPEN_STATUSES = ("requested", "running")
# Google keeps a finished interaction, and Runway a task's output link, for at least a day;
# after that the clip is treated as lost.
GIVE_UP_AFTER = timedelta(days=1)
NOT_SENT = (
    "The worker stopped before the provider answered, so it may have been asked and may "
    "charge for the clip."
)
NOT_RETURNED = "The provider never returned the clip."
MAX_PER_SWEEP = 50


async def find_open_generations(db: AsyncSession) -> list[tuple[UUID, UUID, UUID]]:
    """Returns (record, workspace, user) for open calls whose run finished a while ago."""
    cutoff = datetime.now(UTC) - timedelta(seconds=TOOL_TIMEOUT_SECONDS)
    rows = await db.execute(
        select(MediaGeneration.id, MediaGeneration.workspace_id, AgentRun.user_id)
        .join(AgentRun, AgentRun.id == MediaGeneration.run_id)
        .where(
            MediaGeneration.status.in_(OPEN_STATUSES),
            MediaGeneration.updated_at < cutoff,
            AgentRun.status.in_(TERMINAL_RUN_STATUSES),
        )
        .order_by(MediaGeneration.updated_at)
        .limit(MAX_PER_SWEEP)
    )
    return [(record_id, workspace_id, user_id) for record_id, workspace_id, user_id in rows]


async def settle_open_generation(db: AsyncSession, record_id: UUID) -> None:
    """Saves, fails, or leaves one open call, in the workspace's own tenant context."""
    record = await db.get(MediaGeneration, record_id)
    run = await db.get(AgentRun, record.run_id) if record else None
    if record is None or run is None or run.status not in TERMINAL_RUN_STATUSES:
        return
    await lock_media_generation(db, record)
    if record.status not in OPEN_STATUSES:
        return
    if not record.external_id:
        await settle_media_generation(db, record, "failed", error=NOT_SENT)
        return
    age = datetime.now(UTC) - record.updated_at
    try:
        video = await video_backend(record.route).fetch(
            record.provider_model,
            record.external_id,
            max_bytes=min(settings.MAX_FILE_SIZE_VIDEO, settings.MAX_FILE_SIZE_AGENT_FILE),
        )
    except VideoGenerationError as exc:
        await settle_media_generation(db, record, "failed", error=exc.message)
        await meter_clip(run, record, None, billed_usd=exc.billed_usd)
        return
    if video is None:
        if age > GIVE_UP_AFTER:
            await settle_media_generation(db, record, "failed", error=NOT_RETURNED)
            await meter_clip(run, record, None)
        else:
            # Releases the lock; a later sweep asks the provider again.
            await db.commit()
        return
    await meter_clip(run, record, video)
    deps = await _run_deps(db, run)
    if deps is None:
        await settle_media_generation(
            db,
            record,
            "failed",
            error="The clip was made, but the person who asked for it can't save it here now.",
        )
        return
    if record.request is None:
        await settle_media_generation(db, record, "failed", error="The clip couldn't be saved.")
        return
    try:
        await save_clip(deps, record, video, recovered=True)
    except ToolFailed:
        # save_clip settled the record as failed with the reason.
        logger.info("A recovered clip couldn't be saved", extra={"record_id": str(record.id)})


async def _run_deps(db: AsyncSession, run: AgentRun) -> RuntimeDeps | None:
    """The run's own context, while its user is still an active member of the workspace."""
    membership = await get_active_membership(
        db, workspace_id=run.workspace_id, user_id=run.user_id, load_workspace=True
    )
    user = await db.get(User, run.user_id)
    conversation = await db.get(Conversation, run.conversation_id)
    agent = await db.get(Agent, run.agent_id)
    if (
        membership is None
        or membership.workspace.deleted
        or user is None
        or conversation is None
        or conversation.deleted
        or agent is None
    ):
        return None
    return RuntimeDeps(
        db=db,
        user=user,
        workspace=membership.workspace,
        membership=membership,
        conversation=conversation,
        agent=agent,
        run=run,
        sink=NullSink(run_id=run.id, conversation_id=run.conversation_id),
        envelope=build_run_envelope(run),
        delegation_depth=run.delegation_depth,
    )
