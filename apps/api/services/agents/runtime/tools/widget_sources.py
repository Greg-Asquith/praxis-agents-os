# apps/api/services/agents/runtime/tools/widget_sources.py

"""Checks the account reads a widget declares, and makes each one once before it is saved."""

import asyncio
import json
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import ModelRetry, RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import RuntimeToolDefinition
from services.agents.runtime.tools.registry import (
    get_runtime_tool_definition,
    resolve_selected_tool_names,
)
from services.agents.runtime.untrusted import UntrustedNode
from services.artifacts.widgets.read_source import read_source
from services.artifacts.widgets.schemas import (
    DEFAULT_REFRESH_MINUTES,
    MAX_REFRESH_MINUTES,
    MAX_SWITCH_OPTIONS,
    MIN_REFRESH_MINUTES,
    WIDGET_KEY_PATTERN,
    WidgetAccount,
    WidgetSource,
    WidgetSwitch,
)
from services.integrations.account_reads.authorize_account_read import authorize_account_read
from services.integrations.account_reads.domain import (
    AccountReader,
    AccountReadFailedError,
    AccountReadRefusedError,
    AuthorizedAccountRead,
)
from services.integrations.context.domain import ResolvedContextEntry

# Leaves the tool time to save after the slowest set of checks.
CHECK_TIMEOUT_SECONDS = 90
_CHECKS_AT_ONCE = 4
_SAMPLE_CHARS = 1_500
_REFUSALS = {
    "tool_off": "{tool} isn't a tool you can use without approval, so a widget can't read it",
    "no_access": "{account} isn't available to this person",
    "not_connected": "{account} needs to be reconnected",
}


class WidgetSourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(pattern=WIDGET_KEY_PATTERN)
    tool_name: str = Field(description="The read tool, such as google_analytics_run_report.")
    args: dict[str, Any] = Field(
        description="That tool's arguments, exactly as you would call it. Use relative dates, "
        "because the read repeats."
    )
    account: str | None = Field(
        default=None,
        description="The account's external_id or display_name. Leave out when only one is selected.",
    )
    refresh_minutes: int = Field(
        default=DEFAULT_REFRESH_MINUTES,
        ge=MIN_REFRESH_MINUTES,
        le=MAX_REFRESH_MINUTES,
        description="How old saved data can get. Keep 1440, once a day, for reports. Use about "
        "60 for mail and calendars.",
    )
    switch: Annotated[
        WidgetSwitch | None,
        Field(
            description=f"One choice for the person, such as a period, with 2 to "
            f"{MAX_SWITCH_OPTIONS} options. An option's args replace top-level arguments in args. "
            "Draw it with app.switch(el, key), or app.switch(el, [key, key]) for sources that change "
            "together."
        ),
    ] = None


async def authorize_widget_sources(
    ctx: RunContext[RuntimeDeps], inputs: list[WidgetSourceInput], *, artifact_id: UUID | None
) -> list[tuple[WidgetSource, AuthorizedAccountRead]]:
    """Returns each source to save with permission to read it. Reads nothing yet."""
    return [await _authorize(ctx, item, artifact_id=artifact_id) for item in inputs]


async def read_widget_sources(
    allowed: list[tuple[WidgetSource, AuthorizedAccountRead]],
) -> dict[str, UntrustedNode]:
    """Reads every choice of every source, and returns the start of each default answer.

    Raises:
        ModelRetry: Naming every read that failed.
    """
    slots = asyncio.Semaphore(_CHECKS_AT_ONCE)
    problems: list[str] = []
    samples: dict[str, UntrustedNode] = {}

    async def check(source: WidgetSource, read: AuthorizedAccountRead, option: str) -> None:
        async with slots:
            try:
                answer = await read_source(read, args=source.args_for(option))
            except AccountReadFailedError as exc:
                choice = f", option {option}" if option else ""
                problems.append(f"Source {source.key}{choice}: {exc.detail}")
                return
        if option == source.option_values()[0]:
            samples[source.key] = _sample(read, answer)

    try:
        async with asyncio.timeout(CHECK_TIMEOUT_SECONDS), asyncio.TaskGroup() as checks:
            for source, read in allowed:
                for option in source.option_values():
                    checks.create_task(check(source, read, option))
    except TimeoutError as exc:
        raise ModelRetry(
            "The sources took too long to check. Use fewer sources or options, or shorter periods."
        ) from exc
    if problems:
        raise ModelRetry("Nothing was saved. " + "\n".join(sorted(problems)))
    return samples


async def _authorize(
    ctx: RunContext[RuntimeDeps], item: WidgetSourceInput, *, artifact_id: UUID | None
) -> tuple[WidgetSource, AuthorizedAccountRead]:
    deps = ctx.deps
    definition = get_runtime_tool_definition(item.tool_name)
    if definition is None or not definition.readable_without_run:
        raise ModelRetry(
            f"Source {item.key}: a widget can't read {item.tool_name}. " + _readable_tools(deps)
        )
    entry = _pick_account(item, definition, deps)
    try:
        read = await authorize_account_read(
            deps.db,
            reader=AccountReader(
                user=deps.user,
                workspace=deps.workspace,
                agent_id=deps.agent.id,
                source_key=item.key,
                artifact_id=artifact_id,
            ),
            tool_name=item.tool_name,
            integration_resource_id=entry.integration_resource_id,
        )
    except AccountReadRefusedError as exc:
        reason = _REFUSALS[exc.reason].format(tool=item.tool_name, account=entry.display_name)
        raise ModelRetry(f"Source {item.key}: {reason}.") from exc
    source = WidgetSource(
        key=item.key,
        tool_name=item.tool_name,
        args=item.args,
        account=WidgetAccount(
            integration_resource_id=entry.integration_resource_id,
            provider_key=entry.provider_key,
            display_name=entry.display_name,
        ),
        agent_id=deps.agent.id,
        refresh_minutes=item.refresh_minutes,
        switch=item.switch,
    )
    return source, read


def _readable_tools(deps: RuntimeDeps) -> str:
    names = [
        name
        for name in resolve_selected_tool_names(deps.agent, deps.workspace_tool_definitions)
        if (tool := get_runtime_tool_definition(name)) is not None and tool.readable_without_run
    ]
    if not names:
        return "None of your tools can feed a widget. Save the values to a slot instead."
    return f"It can read: {', '.join(names)}. For anything else, save the values to a slot."


def _pick_account(
    item: WidgetSourceInput, definition: RuntimeToolDefinition, deps: RuntimeDeps
) -> ResolvedContextEntry:
    active = deps.active_context
    entries = active.compatible_entries(definition.integration_binding) if active else ()
    if not entries:
        raise ModelRetry(
            f"Source {item.key}: no account for {item.tool_name} is selected in this conversation."
        )
    if item.account is not None:
        wanted = item.account.strip().casefold()
        entries_named = [
            entry
            for entry in entries
            if wanted in {entry.external_id.casefold(), entry.display_name.casefold()}
        ]
    else:
        entries_named = list(entries)
    if len(entries_named) != 1:
        names = ", ".join(f"{entry.display_name} ({entry.external_id})" for entry in entries)
        raise ModelRetry(f"Source {item.key}: set account to one of these: {names}.")
    return entries_named[0]


def _sample(read: AuthorizedAccountRead, answer: Any) -> UntrustedNode:
    text = json.dumps(answer, ensure_ascii=False)
    return UntrustedNode(
        source_kind="widget_source",
        source_ref=f"{read.definition.name}:{read.entry.external_id}",
        content=text if len(text) <= _SAMPLE_CHARS else f"{text[:_SAMPLE_CHARS]}… (cut short)",
    )
