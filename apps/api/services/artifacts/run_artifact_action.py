# apps/api/services/artifacts/run_artifact_action.py

"""Starts one declared change of an HTML Artifact, which then waits for the person's approval."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError, NotFoundError
from core.rate_limiting import rate_limiter
from core.settings import settings
from models.agent_run import AgentRun
from models.user import User
from models.workspace import Workspace
from services.agent_runs.domain import RUN_TRIGGER_ARTIFACT
from services.agents.runtime.artifact_call import artifact_call_for_run
from services.artifacts.utils import get_artifact_revision, get_artifact_row
from services.artifacts.widgets.run_artifact_call import read_action_result, start_artifact_run
from services.artifacts.widgets.schemas import (
    ArtifactActionRequest,
    ArtifactActionResult,
    read_artifact_settings,
)
from services.integrations.account_reads.authorize_account_read import agent_tool, usable_account
from services.integrations.account_reads.domain import AccountReader, AccountReadRefusedError


async def run_artifact_action(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    artifact_id: UUID,
    request: ArtifactActionRequest,
) -> ArtifactActionResult:
    """Returns once the change waits at the tool's approval card, or says why it can't start.

    Implements "Actions" in docs/architecture/artifacts-that-use-tools.md. The route proves an
    editing role. The change runs as the person, with the tool of the agent that declared it,
    as an Artifact run. Nothing changes until the person approves the card. Ends the caller's
    transaction before the run starts.

    Raises:
        AppValidationError: For values that don't fit the action's inputs.
        NotFoundError: For an Artifact of another workspace or of the platform, one that isn't
            an HTML Artifact, a key the version doesn't declare, or a request ID that another
            action used.
    """
    artifact = await get_artifact_row(
        db, workspace_id=workspace.id, artifact_id=artifact_id, workspace_only=True
    )
    revision = await get_artifact_revision(db, artifact=artifact, version_id=request.version_id)
    declared = read_artifact_settings(revision) if artifact.artifact_type == "html" else None
    action = next(
        (item for item in (declared.actions if declared else []) if item.key == request.key), None
    )
    if action is None:
        raise NotFoundError("This Artifact has no such action", resource_type="artifact")
    args = action.args_with(request.values)
    if args is None:
        raise AppValidationError("Fill in what this change asks for", field="values")
    reader = AccountReader(
        user=actor,
        workspace=workspace,
        agent_id=action.agent_id,
        source_key=action.key,
        artifact_id=artifact.id,
        version_id=revision.id,
    )
    earlier = await _earlier_result(db, reader=reader, request_id=request.request_id)
    if earlier is not None:
        return earlier
    if revision.id != artifact.current_version_id:
        return ArtifactActionResult(status="unavailable", reason="old_version")
    account_id = action.account.integration_resource_id if action.account else None
    try:
        tool, _agent, _defaults = await agent_tool(db, reader=reader, tool_name=action.tool_name)
        binding = tool.integration_binding
        if not tool.can_act_from_artifact or (binding is None) != (account_id is None):
            raise AccountReadRefusedError("tool_off")
        if binding is not None and account_id is not None:
            entry = await usable_account(
                db, reader=reader, definition=tool, integration_resource_id=account_id
            )
            if binding.requires_write and not entry.write_allowed:
                raise AccountReadRefusedError("no_access")
    except AccountReadRefusedError as exc:
        return ArtifactActionResult(status="unavailable", reason=exc.reason)
    await db.commit()
    limit = await rate_limiter.check_rate_limit(
        ip="0.0.0.0",  # noqa: S104 - documented sentinel for a person's subject key
        endpoint=f"artifact_action:{workspace.id}:{actor.id}",
        limit_type="artifact_actions",
        custom_limit=settings.ARTIFACT_ACTION_DAILY_LIMIT,
        custom_window=86_400,
    )
    if not limit.allowed:
        return ArtifactActionResult(status="limited", reason="daily_limit")
    try:
        started = await start_artifact_run(
            reader,
            tool,
            args=args,
            kind="action",
            request_id=request.request_id,
            integration_resource_id=account_id,
        )
    except IntegrityError:
        # The same request arrived twice at once, and the other one holds its run.
        earlier = await _earlier_result(db, reader=reader, request_id=request.request_id)
        return earlier or ArtifactActionResult(status="running")
    except TimeoutError:
        # The run was cancelled before anyone could approve it, so nothing changed.
        return ArtifactActionResult(status="failed")
    run = await db.get(AgentRun, started.run_id, populate_existing=True)
    if run is None:
        return ArtifactActionResult(status="failed")
    return await read_action_result(db, run)


async def _earlier_result(
    db: AsyncSession, *, reader: AccountReader, request_id: UUID
) -> ArtifactActionResult | None:
    """Returns how the run that already holds this request ID stands, or None when none does."""
    run = await db.scalar(
        select(AgentRun)
        .where(
            AgentRun.workspace_id == reader.workspace.id,
            AgentRun.user_id == reader.user.id,
            AgentRun.trigger == RUN_TRIGGER_ARTIFACT,
            AgentRun.metadata_json["artifact_call"]["request_id"].astext == str(request_id),
        )
        .execution_options(populate_existing=True)
    )
    if run is None:
        return None
    call = artifact_call_for_run(run)
    if call.artifact_id != str(reader.artifact_id) or call.key != reader.source_key:
        raise NotFoundError("This Artifact has no such action", resource_type="artifact")
    return await read_action_result(db, run)
