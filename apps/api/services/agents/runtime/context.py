# apps/api/services/agents/runtime/context.py

"""Typed dependencies passed into Pydantic AI runtime tools and hooks."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from models.agent import Agent
from models.agent_run import AgentRun
from models.conversation import Conversation
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.agents.runtime.code_mode.state import CodeModeSession
from services.agents.runtime.envelope import RunEnvelope
from services.agents.runtime.sinks import EventSink
from services.web.utils import RunFetchBudget

if TYPE_CHECKING:
    from services.agents.runtime.execution_control import ExecutionControl
    from services.agents.runtime.tools.contract import RuntimeToolDefinition
    from services.ai_usage.agent_run_accounting import AgentRunMeteringContext
    from services.integrations.context.domain import ResolvedActiveContext


@dataclass
class RunActiveContext:
    """The run's accounts, which grow when the agent selects one mid-run."""

    resolved: ResolvedActiveContext | None = None


@dataclass(frozen=True)
class RuntimeDeps:
    """Application state available to runtime tools and capabilities."""

    db: AsyncSession
    user: User
    workspace: Workspace
    membership: WorkspaceMembership
    conversation: Conversation
    agent: Agent
    run: AgentRun
    sink: EventSink
    envelope: RunEnvelope
    execution_control: ExecutionControl | None = None
    metering: AgentRunMeteringContext | None = None
    delegation_depth: int = 0
    active_context_state: RunActiveContext = field(default_factory=RunActiveContext)
    workspace_tool_definitions: tuple[RuntimeToolDefinition, ...] = ()
    workspace_tool_policies: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    # Lives as long as these deps, so a resumed run starts a fresh count.
    web_fetch_budget: RunFetchBudget = field(default_factory=RunFetchBudget.from_settings)
    page_speed_budget: RunFetchBudget = field(default_factory=RunFetchBudget.for_page_speed)
    # Ends with these deps, so a resume, a delegated child, or a later turn starts empty.
    code_mode_session: CodeModeSession = field(default_factory=CodeModeSession)

    @property
    def active_context(self) -> ResolvedActiveContext | None:
        return self.active_context_state.resolved
