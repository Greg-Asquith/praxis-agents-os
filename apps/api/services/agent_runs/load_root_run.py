# apps/api/services/agent_runs/load_root_run.py

"""Find the run a delegation chain started from."""

import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from models.agent_run import AgentRun
from services.agent_runs.domain import RUN_TRIGGER_DELEGATED

logger = logging.getLogger(__name__)


async def load_root_run(db: AsyncSession, *, run: AgentRun, workspace_id: UUID) -> AgentRun | None:
    """The run itself unless delegated; None when the chain is broken."""
    current = run
    remaining = max(int(run.delegation_depth or 0), 0)
    while current.trigger == RUN_TRIGGER_DELEGATED:
        if current.parent_run_id is None or remaining == 0:
            logger.warning(
                "Delegated run has no resolvable root",
                extra={"agent_run_id": str(run.id)},
            )
            return None
        parent = await db.get(AgentRun, current.parent_run_id)
        if parent is None or parent.workspace_id != workspace_id:
            logger.warning(
                "Delegated run parent is unavailable",
                extra={"agent_run_id": str(run.id)},
            )
            return None
        current = parent
        remaining -= 1
    return current
