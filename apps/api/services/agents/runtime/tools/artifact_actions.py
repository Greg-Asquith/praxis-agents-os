# apps/api/services/agents/runtime/tools/artifact_actions.py

"""Checks the changes an Artifact declares. Nothing is changed until a person approves one."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import ModelRetry, RunContext

from core.exceptions.general import AppValidationError
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.registry import get_runtime_tool_definition
from services.agents.runtime.tools.widget_sources import LookupInput, pick_account, typed_inputs
from services.artifacts.widgets.input_types import MAX_SOURCE_INPUTS
from services.artifacts.widgets.schemas import WIDGET_KEY_PATTERN, ArtifactAction, WidgetAccount
from services.integrations.account_reads.authorize_account_read import agent_tool
from services.integrations.account_reads.domain import AccountReader, AccountReadRefusedError


class ArtifactActionDeclaration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(pattern=WIDGET_KEY_PATTERN)
    label: str = Field(
        min_length=1,
        max_length=60,
        description="Names the change on the approval dialog, in Title Case, such as Send Reply.",
    )
    tool_name: str = Field(
        description="A tool of yours that makes a change, such as gmail_send_message."
    )
    args: dict[str, Any] = Field(
        description="The arguments that stay the same on every use. The page can't change them."
    )
    account: str | None = Field(
        default=None,
        description="The account's external_id or display_name. Leave out when only one is "
        "selected, and for a tool that changes no connected account.",
    )
    inputs: list[LookupInput] = Field(
        default_factory=list,
        max_length=MAX_SOURCE_INPUTS,
        description="The values the page passes on each use, such as a message or a date. "
        "Leave each one out of args. The app reads each input's type from the tool and "
        "refuses any other value. The example is the field's hint and is never sent.",
    )


async def declared_actions(
    ctx: RunContext[RuntimeDeps], items: list[ArtifactActionDeclaration]
) -> list[ArtifactAction]:
    """Returns each action to save. Calls no tool: a change runs only when a person approves it.

    Raises:
        ModelRetry: Naming the first action that can't be saved, and why.
    """
    return [await _declare(ctx, item) for item in items]


async def _declare(ctx: RunContext[RuntimeDeps], item: ArtifactActionDeclaration) -> ArtifactAction:
    deps = ctx.deps
    what = f"Action {item.key}"
    definition = get_runtime_tool_definition(item.tool_name)
    if definition is None or not definition.can_act_from_artifact:
        raise ModelRetry(
            f"{what}: {item.tool_name} can't be an action. An action is a tool that makes a "
            "change and can ask for approval. To show data, use data_sources."
        )
    reader = AccountReader(
        user=deps.user, workspace=deps.workspace, agent_id=deps.agent.id, source_key=item.key
    )
    try:
        await agent_tool(deps.db, reader=reader, tool_name=item.tool_name)
    except AccountReadRefusedError as exc:
        raise ModelRetry(f"{what}: {item.tool_name} isn't a tool you can use.") from exc
    if definition.integration_binding is None:
        if item.account is not None:
            raise ModelRetry(
                f"{what}: {item.tool_name} changes no connected account. Leave account out."
            )
        entry = None
    else:
        entry = pick_account(what, definition, account=item.account, active=deps.active_context)
        if definition.integration_binding.requires_write and not entry.write_allowed:
            raise ModelRetry(f"{what}: {entry.display_name} is read-only for this person.")
    try:
        return ArtifactAction(
            key=item.key,
            label=item.label,
            tool_name=item.tool_name,
            args=item.args,
            account=WidgetAccount(
                integration_resource_id=entry.integration_resource_id,
                provider_key=entry.provider_key,
                display_name=entry.display_name,
            )
            if entry
            else None,
            agent_id=deps.agent.id,
            inputs=typed_inputs(what, definition, item.inputs),
        )
    except AppValidationError as exc:
        raise ModelRetry(f"{what}: {exc.message}") from exc
