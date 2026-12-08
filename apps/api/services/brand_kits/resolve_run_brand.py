# apps/api/services/brand_kits/resolve_run_brand.py

"""Work out which Brand Kit a run uses, or whether the agent must ask."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.agent import AgentSchedule, AgentScheduleRun
from models.agent_run import AgentRun
from models.conversation import Conversation
from models.workspace import Workspace
from services.agent_runs.domain import RUN_TRIGGER_INTERACTIVE, RUN_TRIGGER_SCHEDULED
from services.agent_runs.load_root_run import load_root_run
from services.brand_kits.domain import RunBrand
from services.brand_kits.load_agent_brand_kit import load_agent_brand_kit
from services.brand_kits.utils import choose_brand_kit, list_brand_kit_choices


async def resolve_run_brand(
    db: AsyncSession, *, run: AgentRun, workspace: Workspace, user_id: UUID
) -> RunBrand:
    """Delegated runs follow the run they started from. Only a person's conversation can ask."""
    root = await load_root_run(db, run=run, workspace_id=workspace.id)
    kit_id: UUID | None = None
    no_brand = False
    if root is not None:
        conversation = await db.scalar(
            select(Conversation).where(
                Conversation.id == root.conversation_id,
                Conversation.workspace_id == workspace.id,
            )
        )
        if conversation is not None:
            kit_id, no_brand = conversation.brand_kit_id, conversation.no_brand
        if kit_id is None and not no_brand and root.trigger == RUN_TRIGGER_SCHEDULED:
            kit_id = await _schedule_kit_id(db, run_id=root.id, workspace_id=workspace.id)
    choices = await list_brand_kit_choices(db, workspace_id=workspace.id)
    mode, choice = choose_brand_kit(
        choices,
        kit_id=kit_id,
        no_brand=no_brand,
        # A delegated run has nobody to ask, even when its root is a person's conversation.
        attended=run.trigger == RUN_TRIGGER_INTERACTIVE,
    )
    if choice is None:
        return RunBrand(mode=mode, choices=choices)
    kit = await load_agent_brand_kit(db, workspace=workspace, choice=choice, user_id=user_id)
    return RunBrand(mode="kit" if kit else None, kit=kit, choices=choices)


async def _schedule_kit_id(db: AsyncSession, *, run_id: UUID, workspace_id: UUID) -> UUID | None:
    return await db.scalar(
        select(AgentSchedule.brand_kit_id)
        .join(AgentScheduleRun, AgentScheduleRun.schedule_id == AgentSchedule.id)
        .where(
            AgentScheduleRun.agent_run_id == run_id, AgentScheduleRun.workspace_id == workspace_id
        )
    )
