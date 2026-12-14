# apps/api/tests/support/approvals.py

"""Builds current approval submissions for deterministic runtime scenarios."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic_ai.messages import ModelMessage
from sqlalchemy import select

from core.database import set_session_tenant_context
from models.agent_run import AgentRun
from services.agent_runs.compile_approval_decisions import compile_approval_decisions
from services.agent_runs.schemas import AgentRunResumeDecision, AgentRunResumeRequest
from services.agents.runtime.approval_projection import build_approval_graph, project_approval_graph
from services.agents.runtime.approval_state import load_suspended_message_history
from services.agents.runtime.persistence import HistorySpan

# For approval state whose tests never resume, so no stored rows back it.
UNUSED_HISTORY_SPAN = HistorySpan(start_sequence=None, end_sequence=1, digest="0" * 64)


@dataclass
class ScenarioDecision:
    """A decision whose approval identity is filled from the saved projection."""

    tool_call_id: str
    decision: str
    approval_id: UUID | None = None
    message: str | None = None
    override_args: dict[str, Any] | None = None
    vendor_choice: str | None = None


async def compile_scenario_decisions(db, *, actor, workspace, membership, run, decisions):
    """Submits opaque identities from the persisted root and child approval state."""
    children = await db.scalars(
        select(AgentRun).where(
            AgentRun.parent_run_id == run.id,
            AgentRun.workspace_id == workspace.id,
            AgentRun.user_id == actor.id,
        )
    )
    runs = {child.id: child for child in children}
    runs[run.id] = run
    graph = build_approval_graph(run, runs)
    return await compile_approval_decisions(
        db,
        actor=actor,
        workspace=workspace,
        membership=membership,
        graph=graph,
        runs=runs,
        payload=approval_submission(graph, decisions),
    )


def approval_submission(graph, decisions: Sequence[ScenarioDecision]):
    """Adds current opaque identities to unambiguous scenario decisions."""
    projection = project_approval_graph(graph)
    submitted = []
    for decision in decisions:
        matches = [
            item for item in projection.approvals if item.tool_call_id == decision.tool_call_id
        ]
        identity = matches[0].approval_id if len(matches) == 1 else decision.approval_id
        submitted.append(
            AgentRunResumeDecision(
                tool_call_id=decision.tool_call_id,
                approval_id=identity,
                decision=decision.decision,
                message=decision.message,
                override_args=decision.override_args,
                vendor_choice=decision.vendor_choice,
            )
        )
    return AgentRunResumeRequest(
        approval_revision=projection.approval_revision, decisions=submitted
    )


async def suspended_history(session_factory, run: AgentRun) -> list[ModelMessage]:
    """Rebuilds the history a paused run resumes from, as the resume paths do."""
    async with session_factory() as db:
        await set_session_tenant_context(db, workspace_id=run.workspace_id, user_id=run.user_id)
        return await load_suspended_message_history(db, run)
