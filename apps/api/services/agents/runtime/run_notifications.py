# apps/api/services/agents/runtime/run_notifications.py

"""Postgres notifications that reach agent runs hosted by another process."""

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from services.agent_runs.domain import RUN_STATUS_CANCELLED
from services.agent_runs.execution_state import read_execution_states
from services.agents.runtime.run_manager import RunTaskRegistry, run_task_registry

CANCEL_CHANNEL = "agent_run_cancel"


async def notify_runs_cancelled(db: AsyncSession, run_ids: Iterable[UUID]) -> None:
    """Queues one cancel notification per run; Postgres sends them only if the transaction commits."""
    await db.execute(
        text("SELECT pg_notify(:channel, run_id) FROM unnest(CAST(:run_ids AS text[])) AS run_id"),
        {"channel": CANCEL_CHANNEL, "run_ids": [str(run_id) for run_id in run_ids]},
    )


async def stop_cancelled_local_run(
    payload: str, *, registry: RunTaskRegistry = run_task_registry
) -> None:
    """Stops a run this process hosts once its own row confirms the cancel."""
    try:
        run_id = UUID(payload)
    except ValueError:
        return
    control = registry.execution_control(run_id)
    if control is None:
        return
    states = await read_execution_states(
        run_ids=(run_id,), workspace_id=control.workspace_id, user_id=control.user_id
    )
    state = states.get(run_id)
    if state is not None and state.status == RUN_STATUS_CANCELLED:
        registry.cancel(run_id)
