# apps/api/services/agents/runtime/execute/setup.py

"""Prepare database state, prompt content, and runtime deps for execute_run."""

import asyncio
import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import replace
from uuid import UUID

from pydantic_ai import DeferredToolResults
from pydantic_ai.messages import (
    ModelMessage,
    ToolCallPart,
    UserContent,
)
from pydantic_ai.models import Model
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import ConflictError
from core.settings import settings
from models.agent import Agent
from models.agent_run import AgentRun
from models.conversation import Conversation
from models.workspace import Workspace
from services.agent_runs.domain import (
    RUN_TRIGGER_ARTIFACT,
    RUN_TRIGGER_DELEGATED,
    RUN_TRIGGER_INTERACTIVE,
    RUN_TRIGGER_SCHEDULED,
)
from services.agent_runs.run_outcome_log import mark_run_settled
from services.agent_runs.start_with_lease import start_agent_run_with_lease
from services.agents.delegation_approval import (
    DELEGATED_APPROVAL_KIND,
    DELEGATED_APPROVAL_KIND_KEY,
)
from services.agents.models import resolve_agent_model, resolve_model_context_budget
from services.agents.runtime.artifact_call import artifact_call_for_run
from services.agents.runtime.completion_contract import (
    REPORT_COMPLETION_TOOL_NAME,
    ScheduleCompletionContract,
    completion_contract_from_run_metadata,
    render_completion_contract_instructions,
)
from services.agents.runtime.context import RunActiveContext, RuntimeDeps
from services.agents.runtime.delegation import list_visible_delegate_agents
from services.agents.runtime.dispatch import record_denied_approval_audit_events
from services.agents.runtime.envelope import build_run_envelope
from services.agents.runtime.execution_control import ExecutionControl
from services.agents.runtime.history import (
    HistoryCompaction,
    history_token_budget,
    trim_boundary_count,
    trim_watermark_key,
)
from services.agents.runtime.load_context import (
    AvailableDataset,
    AvailableFile,
    load_actor_context,
)
from services.agents.runtime.loop import _runtime_instructions, build_runtime_agent
from services.agents.runtime.persistence import (
    load_history_watermark_keys,
    load_message_history,
)
from services.agents.runtime.progress_review.grant import RequestGrant
from services.agents.runtime.prompt import render_conversation_context_block
from services.agents.runtime.sinks import EventSink
from services.agents.runtime.subagents.constants import RUN_SUBAGENT_TOOL_NAME
from services.agents.runtime.tools import list_selected_provider_keys
from services.agents.runtime.tools.contract import RuntimeToolDefinition
from services.agents.runtime.tools.workspace_tools import load_workspace_tool_definitions
from services.agents.runtime.usage_limits import (
    EFFECTIVE_USAGE_LIMITS_KEY,
    EffectiveUsageLimits,
    RuntimeUsageLimits,
    SavedUsageLimits,
    intersect_usage_limits,
)
from services.brand_kits.prompt_block import render_brand_block
from services.brand_kits.resolve_run_brand import resolve_run_brand
from services.conversation_summaries.load_history_summary import load_history_summary
from services.files import build_attachment_user_content, resolve_chat_attachments
from services.integrations.context import resolve_active_context
from services.integrations.context.domain import (
    EMPTY_ACTIVE_CONTEXT,
    LIST_AVAILABLE_CONTEXT_TOOL_NAME,
    SET_ACTIVE_CONTEXT_TOOL_NAME,
    ResolvedActiveContext,
)
from services.memories.recall_memories import recall_memories
from services.tools import get_workspace_tool_defaults
from services.tools.domain import WorkspaceToolDefaults

from .types import BuiltRuntimeAgent, PreparedRuntime

logger = logging.getLogger(__name__)


@asynccontextmanager
async def admitted_setup(
    db: AsyncSession, *, control: ExecutionControl | None, sink: EventSink
) -> AsyncIterator[None]:
    """Bounds worker session setup with the admitted continuation's deadline."""
    from services.agents.runtime.execution_control import (
        ExecutionInterruptedError,
        ExecutionPhase,
        InterruptionReason,
    )

    from .finalize import CANCEL_FINALIZE_TIMEOUT
    from .settle_failure import settle_failure
    from .settle_interruption import settle_interruption

    try:
        async with asyncio.timeout_at(control.deadline if control else None):
            yield
    except asyncio.CancelledError as exc:
        if control is not None:
            await settle_interruption(
                db,
                exc=exc,
                event_sink=sink,
                run_id=control.run_id,
                workspace_id=control.workspace_id,
                user_id=control.user_id,
                execution_control=control,
                metering=None,
                max_wait=CANCEL_FINALIZE_TIMEOUT,
            )
        raise
    except Exception as exc:
        raised = exc
        if control is not None:
            if isinstance(exc, TimeoutError):
                control.interrupt(InterruptionReason.DURATION_EXPIRED)
                exc = ExecutionInterruptedError(control.reason)
                exc.__cause__ = raised
            control.advance(ExecutionPhase.FINALISING)
            settled_run = await settle_failure(
                db,
                event_sink=sink,
                started=True,
                run_id=control.run_id,
                exc=exc,
                metering=None,
                owner_instance_id=control.owner_instance_id,
                workspace_id=control.workspace_id,
                user_id=control.user_id,
                max_wait=CANCEL_FINALIZE_TIMEOUT,
                execution_control=control,
            )
            if settled_run is not None:
                mark_run_settled(raised, control.run_id)
        raise


def validate_execution_preconditions(
    run: AgentRun,
    *,
    user_prompt: str | Sequence[UserContent] | None,
    message_history: Sequence[ModelMessage] | None,
    deferred_tool_results: DeferredToolResults | None,
    expected_status: str | None,
) -> None:
    if expected_status is not None and run.status != expected_status:
        raise ConflictError(
            "Agent run is not in the expected state for execution",
            conflicting_resource="agent_run",
            details={
                "run_id": str(run.id),
                "run_status": run.status,
                "expected_status": expected_status,
            },
        )
    if user_prompt is None and deferred_tool_results is None:
        raise ConflictError(
            "Agent run needs a prompt or deferred tool results",
            conflicting_resource="agent_run",
            details={"run_id": str(run.id)},
        )
    if deferred_tool_results is not None and message_history is None:
        raise ConflictError(
            "Agent run resume needs rehydrated message history",
            conflicting_resource="agent_run",
            details={"run_id": str(run.id)},
        )


async def start_run(
    db: AsyncSession,
    run: AgentRun,
    *,
    owner_instance_id: str | None,
) -> None:
    await start_agent_run_with_lease(
        db,
        run,
        owner_instance_id=owner_instance_id,
    )
    await db.commit()


async def prepare_runtime(
    db: AsyncSession,
    *,
    run: AgentRun,
    conversation: Conversation,
    agent: Agent,
    model: Model | None,
    event_sink: EventSink,
    user_prompt: str | Sequence[UserContent] | None,
    attachment_file_ids: Sequence[UUID],
    message_history: Sequence[ModelMessage] | None,
    deferred_tool_results: DeferredToolResults | None,
    available_files: Sequence[AvailableFile],
    available_datasets: Sequence[AvailableDataset],
    inherited_usage_limits: EffectiveUsageLimits | None = None,
    request_grant: RequestGrant | None = None,
) -> PreparedRuntime:
    user, workspace, membership = await load_actor_context(db, run)
    conversation_context_block = render_conversation_context_block(
        user=user,
        workspace=workspace,
    )
    try:
        active_context = await resolve_active_context(
            db,
            run=run,
            user=user,
            workspace=workspace,
        )
    except Exception:
        logger.exception(
            "Active integration context resolution failed; continuing without context",
            extra={"agent_run_id": str(run.id)},
        )
        active_context = EMPTY_ACTIVE_CONTEXT
    brand_block = await _brand_block(db, run=run, workspace=workspace, user_id=user.id)
    prepared_prompt = await assemble_user_prompt(
        db,
        workspace=workspace,
        agent=agent,
        user_prompt=user_prompt,
        attachment_file_ids=attachment_file_ids,
        conversation_id=conversation.id,
    )
    completion_contract = (
        completion_contract_from_run_metadata(run.metadata_json)
        if run.trigger == RUN_TRIGGER_SCHEDULED
        else None
    )
    completion_contract_block = render_completion_contract_instructions(completion_contract)
    completion_tool_names = (
        (REPORT_COMPLETION_TOOL_NAME,)
        if completion_contract is not None and completion_contract.required
        else ()
    )
    workspace_definitions = await load_workspace_tool_definitions(db, workspace)
    tool_defaults = await get_workspace_tool_defaults(db, workspace)
    selected_provider_keys = list_selected_provider_keys(
        agent,
        workspace=workspace,
        disabled_tool_names=tool_defaults.disabled,
        workspace_definitions=workspace_definitions,
    )
    # Nobody can answer for a schedule or event, and a delegate uses its root run's accounts.
    agent_can_select = (
        workspace.agent_context_selection_enabled
        and run.trigger == RUN_TRIGGER_INTERACTIVE
        and bool(selected_provider_keys)
    )
    active_context = replace(
        active_context,
        agent_can_select=agent_can_select,
        unselected_provider_keys=tuple(
            key for key in active_context.unselected_provider_keys if key in selected_provider_keys
        ),
    )
    built_agent = await build_agent_for_run(
        db,
        run=run,
        agent=agent,
        model=model,
        workspace=workspace,
        conversation=conversation,
        message_history=message_history,
        deferred_tool_results=deferred_tool_results,
        conversation_context_block=conversation_context_block,
        completion_contract_block=completion_contract_block,
        completion_contract=completion_contract,
        additional_tool_names=(
            *completion_tool_names,
            *(
                (LIST_AVAILABLE_CONTEXT_TOOL_NAME, SET_ACTIVE_CONTEXT_TOOL_NAME)
                if agent_can_select
                else ()
            ),
        ),
        available_files=available_files,
        available_datasets=available_datasets,
        active_context=active_context,
        brand_block=brand_block,
        workspace_definitions=workspace_definitions,
        tool_defaults=tool_defaults,
        inherited_usage_limits=inherited_usage_limits,
        request_grant=request_grant,
    )
    deps = RuntimeDeps(
        db=db,
        user=user,
        workspace=workspace,
        membership=membership,
        conversation=conversation,
        agent=agent,
        run=run,
        sink=event_sink,
        envelope=build_run_envelope(run),
        delegation_depth=run.delegation_depth or 0,
        active_context_state=RunActiveContext(active_context),
        workspace_tool_definitions=tuple(workspace_definitions),
        workspace_tool_policies=tool_defaults.policies,
    )
    if deferred_tool_results is not None:
        await record_denied_approval_audit_events(
            deps=deps,
            message_history=built_agent.history,
            deferred_tool_results=deferred_tool_results,
        )
    return PreparedRuntime(
        user_prompt=prepared_prompt,
        built_agent=built_agent,
        deps=deps,
    )


async def _brand_block(
    db: AsyncSession, *, run: AgentRun, workspace: Workspace, user_id: UUID
) -> str:
    """The run's Brand Kit block; a failure leaves the run without a brand."""
    try:
        async with db.begin_nested():
            brand = await resolve_run_brand(db, run=run, workspace=workspace, user_id=user_id)
    except Exception:
        logger.exception(
            "Brand Kit resolution failed; continuing without a brand",
            extra={"agent_run_id": str(run.id)},
        )
        return ""
    return render_brand_block(brand)


async def add_recalled_memories(
    db: AsyncSession,
    *,
    run: AgentRun,
    agent: Agent,
    user_prompt: str | Sequence[UserContent],
    history: Sequence[ModelMessage],
) -> str | Sequence[UserContent]:
    """Add the memories that relate to the turn's text after it; recall never fails a turn."""
    query = (
        user_prompt
        if isinstance(user_prompt, str)
        else " ".join(item for item in user_prompt if isinstance(item, str))
    )
    try:
        async with db.begin_nested():
            user, workspace, _membership = await load_actor_context(db, run)
            recalled = await recall_memories(
                db, workspace=workspace, agent=agent, user=user, query=query, history=history
            )
    except Exception:
        logger.exception(
            "Memory recall failed; continuing without memories",
            extra={"agent_run_id": str(run.id)},
        )
        return user_prompt
    if recalled is None:
        return user_prompt
    if isinstance(user_prompt, str):
        return [user_prompt, recalled]
    return [*user_prompt, recalled]


async def assemble_user_prompt(
    db: AsyncSession,
    *,
    workspace: Workspace,
    agent: Agent,
    user_prompt: str | Sequence[UserContent] | None,
    attachment_file_ids: Sequence[UUID],
    conversation_id: UUID | None = None,
) -> str | Sequence[UserContent] | None:
    if not attachment_file_ids:
        return user_prompt

    attachment_files = await resolve_chat_attachments(
        db,
        workspace=workspace,
        agent=agent,
        file_ids=attachment_file_ids,
        conversation_id=conversation_id,
    )
    attachment_contents = await build_attachment_user_content(
        db,
        files=attachment_files,
    )
    if isinstance(user_prompt, str):
        return [user_prompt, *attachment_contents]
    if user_prompt is not None:
        return [*user_prompt, *attachment_contents]
    return user_prompt


async def build_agent_for_run(
    db: AsyncSession,
    *,
    run: AgentRun,
    agent: Agent,
    model: Model | None,
    workspace: Workspace,
    conversation: Conversation,
    message_history: Sequence[ModelMessage] | None,
    deferred_tool_results: DeferredToolResults | None,
    conversation_context_block: str,
    completion_contract_block: str,
    completion_contract: ScheduleCompletionContract | None,
    additional_tool_names: Sequence[str],
    available_files: Sequence[AvailableFile],
    available_datasets: Sequence[AvailableDataset],
    active_context: ResolvedActiveContext,
    workspace_definitions: Sequence[RuntimeToolDefinition],
    tool_defaults: WorkspaceToolDefaults,
    brand_block: str = "",
    inherited_usage_limits: EffectiveUsageLimits | None = None,
    request_grant: RequestGrant | None = None,
) -> BuiltRuntimeAgent:
    is_artifact_run = run.trigger == RUN_TRIGGER_ARTIFACT
    enable_delegation = run.trigger != RUN_TRIGGER_DELEGATED and not is_artifact_run
    # Only presence matters here; the tools list delegates themselves.
    delegate_agents = (
        await list_visible_delegate_agents(db, caller=agent, workspace=workspace, limit=1)
        if enable_delegation
        else []
    )
    # Pydantic AI still needs the original tool registered to resolve an approved deferred delegation; the tool body re-checks live policy.
    force_delegation_tools = has_delegated_deferred_results(deferred_tool_results)
    skipped_tool_names: list[str] = []
    history = (
        list(message_history)
        if message_history is not None
        else await load_message_history(db, conversation_id=conversation.id)
    )
    # A resumed sub-agent approval needs the tool registered; its body re-checks the setting.
    include_subagents = enable_delegation and (
        bool(agent.subagents_enabled)
        or RUN_SUBAGENT_TOOL_NAME in resumed_tool_names(history, deferred_tool_results)
    )
    history_compaction = await _prepare_history_compaction(
        db,
        agent=agent,
        workspace=workspace,
        conversation=conversation,
        history=history,
        include_delegation=enable_delegation,
        conversation_context_block=conversation_context_block,
        completion_contract_block=completion_contract_block,
        available_files=available_files,
        available_datasets=available_datasets,
        active_context=active_context,
        brand_block=brand_block,
        exclude_run_id=run.id if message_history is not None else None,
    )
    runtime_agent = build_runtime_agent(
        agent,
        model=model,
        delegate_agents=delegate_agents,
        enable_delegation=enable_delegation,
        force_delegation_tools=force_delegation_tools,
        include_subagents=include_subagents,
        conversation_context_block=conversation_context_block,
        completion_contract_block=completion_contract_block,
        completion_contract=completion_contract,
        available_files=available_files,
        available_datasets=available_datasets,
        active_context=active_context,
        brand_block=brand_block,
        skipped_tool_names=skipped_tool_names,
        workspace=workspace,
        disabled_tool_names=tool_defaults.disabled,
        workspace_policies=tool_defaults.policies,
        additional_tool_names=additional_tool_names,
        workspace_definitions=workspace_definitions,
        history_compaction=history_compaction,
        only_tool_name=artifact_call_for_run(run).tool_name if is_artifact_run else None,
    )
    metadata = dict(run.metadata_json or {})
    saved = (
        SavedUsageLimits.model_validate(metadata[EFFECTIVE_USAGE_LIMITS_KEY]).limits
        if EFFECTIVE_USAGE_LIMITS_KEY in metadata
        else None
    )
    resolved = EffectiveUsageLimits.from_sdk(runtime_agent.usage_limits)
    accepted = saved or inherited_usage_limits
    if accepted is not None:
        resolved = resolved.model_copy(update={"cached_token_weight": accepted.cached_token_weight})
    effective = intersect_usage_limits(resolved, saved, inherited_usage_limits)
    runtime_agent = replace(
        runtime_agent,
        usage_limits=RuntimeUsageLimits(effective, inherited_usage_limits, grant=request_grant),
    )
    metadata[EFFECTIVE_USAGE_LIMITS_KEY] = SavedUsageLimits(limits=effective).model_dump(
        mode="json"
    )
    run.metadata_json = metadata
    _record_skipped_runtime_tools(run, skipped_tool_names)
    run.model_name = runtime_agent.resolved_model.qualified_id

    await db.commit()
    return BuiltRuntimeAgent(runtime_agent=runtime_agent, history=history)


async def _prepare_history_compaction(
    db: AsyncSession,
    *,
    agent: Agent,
    workspace: Workspace,
    conversation: Conversation,
    history: list[ModelMessage],
    include_delegation: bool,
    conversation_context_block: str,
    completion_contract_block: str,
    available_files: Sequence[AvailableFile],
    available_datasets: Sequence[AvailableDataset],
    active_context: ResolvedActiveContext,
    brand_block: str,
    exclude_run_id: UUID | None,
) -> HistoryCompaction:
    max_turns = settings.AGENT_HISTORY_MAX_TURNS
    if max_turns is None:
        return HistoryCompaction()

    resolved_model = resolve_agent_model(agent, workspace=workspace)
    model_context = resolve_model_context_budget(resolved_model)
    system_prompt = _runtime_instructions(
        agent,
        include_delegation=include_delegation,
        conversation_context_block=conversation_context_block,
        completion_contract_block=completion_contract_block,
        available_files=available_files,
        available_datasets=available_datasets,
        active_context=active_context,
        brand_block=brand_block,
        chars_per_token=model_context.chars_per_token,
    )
    budget = history_token_budget(
        system_prompt=system_prompt,
        context_window=model_context.context_window,
        chars_per_token=model_context.chars_per_token,
        context_fraction=settings.AGENT_HISTORY_CONTEXT_FRACTION,
    )
    boundary_count = trim_boundary_count(history)
    boundary_keys = await load_history_watermark_keys(
        db,
        conversation_id=conversation.id,
        limit=boundary_count,
        exclude_run_id=exclude_run_id,
    )
    watermark_key = trim_watermark_key(
        history,
        max_turns=max_turns,
        keep_turns=settings.AGENT_HISTORY_KEEP_TURNS,
        budget=budget,
        boundary_keys=boundary_keys,
    )
    summary = await load_history_summary(
        db,
        conversation_id=conversation.id,
        watermark_key=watermark_key,
    )
    return HistoryCompaction(
        summary=summary,
        budget=budget,
        boundary_keys=boundary_keys,
    )


def _record_skipped_runtime_tools(run: AgentRun, skipped_tool_names: Sequence[str]) -> None:
    if not skipped_tool_names:
        return
    metadata = dict(run.metadata_json or {})
    existing = metadata.get("skipped_tool_names", [])
    existing_names = existing if isinstance(existing, list) else []
    metadata["skipped_tool_names"] = sorted(
        {
            *(name for name in existing_names if isinstance(name, str)),
            *skipped_tool_names,
        }
    )
    run.metadata_json = metadata


def has_delegated_deferred_results(
    deferred_tool_results: DeferredToolResults | None,
) -> bool:
    if deferred_tool_results is None:
        return False

    return any(
        isinstance(metadata, dict)
        and metadata.get(DELEGATED_APPROVAL_KIND_KEY) == DELEGATED_APPROVAL_KIND
        for metadata in deferred_tool_results.metadata.values()
    )


def resumed_tool_names(
    history: Sequence[ModelMessage],
    deferred_tool_results: DeferredToolResults | None,
) -> frozenset[str]:
    """Return the names of the tool calls a resume is deciding."""
    if deferred_tool_results is None:
        return frozenset()
    return frozenset(
        part.tool_name
        for message in history
        for part in message.parts
        if isinstance(part, ToolCallPart) and part.tool_call_id in deferred_tool_results.approvals
    )
