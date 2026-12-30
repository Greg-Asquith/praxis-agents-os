# apps/api/services/integrations/account_reads/authorize_account_read.py

"""Checks that an agent's saved source can be read now, by this person, on this account."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.agent import Agent
from services.agents.runtime.tools.contract import TOOL_POLICY_AUTO, RuntimeToolDefinition
from services.agents.runtime.tools.permissions import is_tool_allowed, resolve_tool_policy
from services.agents.runtime.tools.registry import (
    get_runtime_tool_definition,
    resolve_selected_tool_names,
)
from services.integrations.account_reads.domain import (
    AccountReader,
    AccountReadRefusedError,
    AuthorizedAccountRead,
)
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.context.resolve_active_context import resolve_active_context_targets
from services.integrations.context.schemas import ActiveContextSelectionValue
from services.tools.domain import WorkspaceToolDefaults
from services.tools.get_workspace_tool_defaults import get_workspace_tool_defaults

# The person can fix these by reconnecting. Every other reason means they have no access.
_RECONNECT_REASONS = frozenset(
    {
        "connection_needs_credential",
        "connection_needs_reauth",
        "connection_revoked",
        "connection_error",
        "connection_inactive",
    }
)


async def authorize_account_read(
    db: AsyncSession, *, reader: AccountReader, tool_name: str, integration_resource_id: UUID
) -> AuthorizedAccountRead:
    """Implements checks 4 to 6 of docs/architecture/account-reads-without-a-run.md.

    Raises:
        AccountReadRefusedError: On the first check that fails.
    """
    definition = await allowed_read_tool(db, reader=reader, tool_name=tool_name)
    entry = await usable_account(
        db,
        reader=reader,
        definition=definition,
        integration_resource_id=integration_resource_id,
    )
    return AuthorizedAccountRead(reader=reader, definition=definition, entry=entry)


async def allowed_read_tool(
    db: AsyncSession, *, reader: AccountReader, tool_name: str, through_run: bool = False
) -> RuntimeToolDefinition:
    """Returns the tool when the source's agent still has it and it needs no approval.

    Raises:
        AccountReadRefusedError: When the agent, the workspace, or the tool's policy rules it out.
    """
    definition, agent, defaults = await agent_tool(db, reader=reader, tool_name=tool_name)
    if (
        not (definition.run_read if through_run else definition.readable_without_run)
        or resolve_tool_policy(
            definition,
            agent_policies=agent.tool_policies or {},
            workspace_policies=defaults.policies,
        )
        != TOOL_POLICY_AUTO
    ):
        raise AccountReadRefusedError("tool_off")
    return definition


async def agent_tool(
    db: AsyncSession, *, reader: AccountReader, tool_name: str
) -> tuple[RuntimeToolDefinition, Agent, WorkspaceToolDefaults]:
    """Returns the tool when the declaring agent is active, still has it, and may use it.

    Raises:
        AccountReadRefusedError: When the agent or the workspace rules the tool out.
    """
    definition = get_runtime_tool_definition(tool_name)
    agent = await db.scalar(
        select(Agent).where(
            Agent.id == reader.agent_id,
            Agent.workspace_id == reader.workspace.id,
            Agent.is_active.is_(True),
            Agent.deleted.is_(False),
        )
    )
    if (
        definition is None
        or agent is None
        # Every agent has an auto-mounted tool, such as search_knowledge, with no selection.
        or not (definition.auto_mount or tool_name in resolve_selected_tool_names(agent))
    ):
        raise AccountReadRefusedError("tool_off")
    defaults = await get_workspace_tool_defaults(db, reader.workspace)
    if not is_tool_allowed(
        definition, workspace=reader.workspace, agent=agent, disabled_tool_names=defaults.disabled
    ):
        raise AccountReadRefusedError("tool_off")
    return definition, agent, defaults


async def usable_account(
    db: AsyncSession,
    *,
    reader: AccountReader,
    definition: RuntimeToolDefinition,
    integration_resource_id: UUID,
) -> ResolvedContextEntry:
    """Returns the one account when this person can use it with the tool now.

    Raises:
        AccountReadRefusedError: When the account needs reconnecting or the person has no access.
    """
    resolved = await resolve_active_context_targets(
        db,
        selections=[ActiveContextSelectionValue.for_resource(integration_resource_id)],
        user=reader.user,
        workspace=reader.workspace,
    )
    entries = resolved.compatible_entries(definition.integration_binding)
    if len(entries) == 1:
        return entries[0]
    if any(item.reason in _RECONNECT_REASONS for item in resolved.unavailable):
        raise AccountReadRefusedError("not_connected")
    raise AccountReadRefusedError("no_access")
