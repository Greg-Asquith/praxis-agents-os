# apps/api/services/artifacts/widgets/read_action_result.py

"""Reports how one change that an Artifact asked for stands, from the run's own record."""

from typing import Any

from pydantic_ai.messages import BaseToolReturnPart
from sqlalchemy.ext.asyncio import AsyncSession

from models.agent_run import AgentRun
from services.agent_runs.domain import RUN_STATUS_AWAITING_APPROVAL, TERMINAL_RUN_STATUSES
from services.agents.runtime.artifact_call import artifact_call_for_run
from services.agents.runtime.untrusted import unwrap_untrusted_content
from services.artifacts.widgets.run_artifact_call import tool_call_answer
from services.artifacts.widgets.schemas import ArtifactActionResult, ArtifactActionStatus


async def read_action_result(db: AsyncSession, run: AgentRun) -> ArtifactActionResult:
    """Returns a status and nothing the tool said."""
    if run.status == RUN_STATUS_AWAITING_APPROVAL:
        return ArtifactActionResult(status="awaiting_approval", run_id=run.id)
    if run.status not in TERMINAL_RUN_STATUSES:
        return ArtifactActionResult(status="running", run_id=run.id)
    call = artifact_call_for_run(run)
    part = await tool_call_answer(
        db, conversation_id=run.conversation_id, tool_call_id=call.tool_call_id
    )
    if part is None:
        return ArtifactActionResult(status="no_result", run_id=run.id)
    outcome = part.outcome if isinstance(part, BaseToolReturnPart) else "retried"
    status: ArtifactActionStatus = (
        _account_status(unwrap_untrusted_content(part.content))
        if outcome == "success"
        else "declined"
        if outcome == "denied"
        else "failed"
    )
    return ArtifactActionResult(status=status, run_id=run.id)


def _account_status(content: Any) -> ArtifactActionStatus:
    """Reads the answer of a tool that changes a connected account.

    Such a tool returns normally when the account refused the change, and says so for each
    account. A change that may have been made is reported as having no result.
    """
    results = content.get("results") if isinstance(content, dict) else None
    codes = [
        item.get("error_code")
        for item in (results if isinstance(results, list) else [])
        if isinstance(item, dict) and item.get("status") == "error"
    ]
    if not codes:
        return "done"
    return "no_result" if "unverified_mutation" in codes else "failed"
