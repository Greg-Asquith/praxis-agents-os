# apps/api/services/agents/runtime/loop.py

"""Construct the Pydantic AI agent used by one Praxis runtime turn."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic_ai import Agent as PydanticAgent, DeferredToolRequests
from pydantic_ai.models import Model
from pydantic_ai.usage import UsageLimits

from core.settings import settings
from models.agent import Agent
from services.agents.models import (
    build_model,
    resolve_agent_model,
    resolve_model_context_budget,
)
from services.agents.models.domain import ResolvedModel
from services.agents.runtime.capabilities import build_runtime_capabilities
from services.agents.runtime.completion_contract import ScheduleCompletionContract
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.history import HistoryCompaction, HistoryTrimmer
from services.agents.runtime.load_context import AvailableDataset, AvailableFile
from services.agents.runtime.prompt import (
    build_system_prompt,
    current_time_instruction,
    runtime_prompt_blocks,
)
from services.agents.runtime.skills import build_internal_skill_capabilities
from services.agents.runtime.tools import build_runtime_tools
from services.agents.runtime.tools.contract import RuntimeToolDefinition, ToolPolicy
from services.agents.runtime.usage_limits import EffectiveUsageLimits, intersect_usage_limits

if TYPE_CHECKING:
    from services.integrations.context.domain import ResolvedActiveContext


# Large write tools often need a few corrections before their arguments pass every check.
TOOL_RETRIES = 3


@dataclass(frozen=True)
class RuntimeAgent:
    """The constructed Pydantic AI agent and the resolved limits behind it."""

    agent: PydanticAgent[RuntimeDeps, str | DeferredToolRequests]
    resolved_model: ResolvedModel
    usage_limits: UsageLimits
    history_trimmer: HistoryTrimmer


def build_runtime_agent(
    agent: Agent,
    *,
    model: Model | None = None,
    delegate_agents: Sequence[Agent] = (),
    enable_delegation: bool = True,
    force_delegation_tools: bool = False,
    include_subagents: bool = False,
    conversation_context_block: str = "",
    completion_contract_block: str = "",
    completion_contract: ScheduleCompletionContract | None = None,
    available_files: Sequence[AvailableFile] = (),
    available_datasets: Sequence[AvailableDataset] = (),
    active_context: ResolvedActiveContext | None = None,
    brand_block: str = "",
    skipped_tool_names: list[str] | None = None,
    workspace: object | None = None,
    disabled_tool_names: frozenset[str] = frozenset(),
    workspace_policies: Mapping[str, ToolPolicy] | None = None,
    additional_tool_names: Sequence[str] = (),
    workspace_definitions: Sequence[RuntimeToolDefinition] = (),
    history_compaction: HistoryCompaction | None = None,
    only_tool_name: str | None = None,
) -> RuntimeAgent:
    """Build a Pydantic AI agent for one Praxis agent configuration."""
    resolved_model = resolve_agent_model(agent, workspace=workspace)
    runtime_model = model or build_model(resolved_model)
    include_delegation = enable_delegation and (bool(delegate_agents) or force_delegation_tools)
    model_context = resolve_model_context_budget(resolved_model)
    trimmer_out: list[HistoryTrimmer] = []
    instructions = _runtime_instructions(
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

    return RuntimeAgent(
        agent=PydanticAgent(
            runtime_model,
            name=_agent_name(agent),
            instructions=[instructions, current_time_instruction],
            deps_type=RuntimeDeps,
            output_type=[str, DeferredToolRequests],
            retries={"tools": TOOL_RETRIES},
            tools=build_runtime_tools(
                agent,
                include_delegation=include_delegation,
                include_subagents=include_subagents,
                active_context=active_context,
                skipped_tool_names=skipped_tool_names,
                workspace=workspace,
                disabled_tool_names=disabled_tool_names,
                workspace_policies=workspace_policies,
                additional_tool_names=additional_tool_names,
                workspace_definitions=workspace_definitions,
                only_tool_name=only_tool_name,
            ),
            capabilities=[
                *build_runtime_capabilities(
                    agent,
                    history_compaction=history_compaction,
                    trimmer_out=trimmer_out,
                    agent_can_select=active_context is not None and active_context.agent_can_select,
                ),
                *build_internal_skill_capabilities(),
            ],
        ),
        resolved_model=resolved_model,
        usage_limits=intersect_usage_limits(
            EffectiveUsageLimits(
                request_limit=resolved_model.max_steps,
                total_tokens_limit=(
                    settings.AGENT_RUN_TOTAL_TOKENS_LIMIT
                    if settings.AGENT_RUN_TOTAL_TOKENS_LIMIT is not None
                    else model_context.context_window
                    * settings.AGENT_RUN_TOTAL_TOKENS_WINDOW_MULTIPLIER
                ),
                cached_token_weight=settings.AGENT_RUN_CACHED_TOKEN_WEIGHT,
            ),
            EffectiveUsageLimits(
                hard_request_limit=completion_contract.max_requests,
                total_tokens_limit=completion_contract.max_total_tokens,
                cached_token_weight=settings.AGENT_RUN_CACHED_TOKEN_WEIGHT,
            )
            if completion_contract is not None
            else None,
        ).to_sdk(),
        history_trimmer=trimmer_out[0],
    )


def _agent_name(agent: Agent) -> str:
    slug = agent.slug or str(agent.id)
    safe_slug = re.sub(r"[^0-9A-Za-z_]+", "_", slug).strip("_")
    return f"praxis_agent_{safe_slug or 'unnamed'}"


def _runtime_instructions(
    agent: Agent,
    *,
    include_delegation: bool,
    conversation_context_block: str = "",
    completion_contract_block: str = "",
    available_files: Sequence[AvailableFile] = (),
    available_datasets: Sequence[AvailableDataset] = (),
    active_context: ResolvedActiveContext | None = None,
    brand_block: str = "",
    chars_per_token: float = 4.0,
) -> str:
    from services.integrations.context.prompt_block import render_active_context_block

    return build_system_prompt(
        runtime_prompt_blocks(
            agent,
            include_delegation=include_delegation,
            conversation_context_block=conversation_context_block,
            completion_contract_block=completion_contract_block,
            available_files=available_files,
            available_datasets=available_datasets,
            active_context_block=(
                render_active_context_block(active_context) if active_context is not None else ""
            ),
            brand_block=brand_block,
        ),
        chars_per_token=chars_per_token,
    )
