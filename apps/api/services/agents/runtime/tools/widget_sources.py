# apps/api/services/agents/runtime/tools/widget_sources.py

"""Checks the reads a widget or an Artifact declares, and makes each one once before it is saved."""

import asyncio
import json
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import ModelRetry, RunContext

from core.exceptions.general import AppValidationError
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import TOOL_EGRESS_ARBITRARY_URL, RuntimeToolDefinition
from services.agents.runtime.tools.registry import (
    get_runtime_tool_definition,
)
from services.agents.runtime.untrusted import UntrustedNode
from services.artifacts.widgets.input_types import (
    INPUT_NAME_PATTERN,
    MAX_SOURCE_INPUTS,
    ArtifactActionInput,
    InputValue,
    input_type_at,
)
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
from services.integrations.account_reads.authorize_account_read import (
    allowed_read_tool,
    authorize_account_read,
)
from services.integrations.account_reads.domain import (
    AccountReader,
    AccountReadFailedError,
    AccountReadRefusedError,
    AuthorizedAccountRead,
    AuthorizedRunRead,
)
from services.integrations.context.domain import ResolvedActiveContext, ResolvedContextEntry

# Leaves the tool time to save after the slowest set of checks.
CHECK_TIMEOUT_SECONDS = 90
_CHECKS_AT_ONCE = 4
_SAMPLE_CHARS = 1_500
type _AuthorizedRead = AuthorizedAccountRead | AuthorizedRunRead
_REFUSALS = {
    "tool_off": "{tool} isn't a tool you can use without approval, so it can't be a source",
    "no_access": "{account} isn't available to this person",
    "not_connected": "{account} needs to be reconnected",
}


class LookupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        max_length=96,
        pattern=INPUT_NAME_PATTERN,
        description="The argument to fill in, or a dotted path into one, such as filters.0.value.",
    )
    label: str = Field(min_length=1, max_length=40, description="The field's label, in Title Case.")
    example: InputValue = Field(
        description="A realistic value. The read runs once with it before anything is saved, "
        "and the form shows it as a hint."
    )


class WidgetSourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(pattern=WIDGET_KEY_PATTERN)
    tool_name: str = Field(
        description="The read tool, such as google_analytics_run_report or search_knowledge."
    )
    args: dict[str, Any] = Field(
        description="That tool's arguments, exactly as you would call it. Use relative dates, "
        "because the read repeats."
    )
    account: str | None = Field(
        default=None,
        description="The account's external_id or display_name. Leave out when only one is "
        "selected, and for a tool that reads no connected account.",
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
    inputs: list[LookupInput] = Field(
        default_factory=list,
        max_length=MAX_SOURCE_INPUTS,
        description="For an html artifact only. Values the person enters on each read, such as "
        "a search or a date. Leave each one out of args. The app reads each input's type from "
        "the tool and refuses any other value. Such a source is read only when the person asks, "
        "and never saved, so draw it with app.form or app.lookup, not app.onData. Not with a "
        "switch.",
    )


async def authorize_widget_sources(
    ctx: RunContext[RuntimeDeps], inputs: list[WidgetSourceInput], *, artifact_id: UUID | None
) -> list[tuple[WidgetSource, _AuthorizedRead]]:
    """Returns each source to save with permission to read it. Reads nothing yet."""
    return [await _authorize(ctx, item, artifact_id=artifact_id) for item in inputs]


async def read_widget_sources(
    allowed: list[tuple[WidgetSource, _AuthorizedRead]],
) -> dict[str, UntrustedNode]:
    """Reads every choice of every source, and returns the start of each default answer.

    Raises:
        ModelRetry: Naming every read that failed.
    """
    slots = asyncio.Semaphore(_CHECKS_AT_ONCE)
    problems: list[str] = []
    samples: dict[str, UntrustedNode] = {}

    async def check(source: WidgetSource, read: _AuthorizedRead, option: str) -> None:
        choice = f", option {option}" if option else ""
        async with slots:
            args = source.example_args() if source.inputs else source.args_for(option)
            try:
                answer = await read_source(read, args=args)
            except AccountReadFailedError as exc:
                problems.append(f"Source {source.key}{choice}: {exc.detail}")
                return
            except AccountReadRefusedError:
                problems.append(
                    f"Source {source.key}{choice}: {source.tool_name} asked for approval, "
                    "so it can't be a source."
                )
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
) -> tuple[WidgetSource, _AuthorizedRead]:
    deps = ctx.deps
    definition = get_runtime_tool_definition(item.tool_name)
    through_run = definition is not None and definition.run_read is not None
    if definition is None or not (through_run or definition.readable_without_run):
        raise ModelRetry(
            f"Source {item.key}: {item.tool_name} can't be a source. A source is a tool that "
            "reads a connected account without approval, search_knowledge, or web_search. For "
            "anything else, save the values to a slot."
        )
    if through_run and item.account is not None:
        raise ModelRetry(
            f"Source {item.key}: {item.tool_name} reads no connected account. Leave account out."
        )
    reader = AccountReader(
        user=deps.user,
        workspace=deps.workspace,
        agent_id=deps.agent.id,
        source_key=item.key,
        artifact_id=artifact_id,
    )
    entry = (
        None
        if through_run
        else pick_account(
            f"Source {item.key}", definition, account=item.account, active=deps.active_context
        )
    )
    read: _AuthorizedRead
    try:
        if entry is None:
            await allowed_read_tool(
                deps.db, reader=reader, tool_name=item.tool_name, through_run=True
            )
            read = AuthorizedRunRead(reader=reader, definition=definition)
        else:
            read = await authorize_account_read(
                deps.db,
                reader=reader,
                tool_name=item.tool_name,
                integration_resource_id=entry.integration_resource_id,
            )
    except AccountReadRefusedError as exc:
        reason = _REFUSALS[exc.reason].format(
            tool=item.tool_name, account=entry.display_name if entry else ""
        )
        raise ModelRetry(f"Source {item.key}: {reason}.") from exc
    try:
        source = WidgetSource(
            key=item.key,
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
            refresh_minutes=item.refresh_minutes,
            switch=item.switch,
            inputs=_lookup_inputs(item, definition),
        )
    except AppValidationError as exc:
        raise ModelRetry(f"Source {item.key}: {exc.message}") from exc
    return source, read


def _lookup_inputs(
    item: WidgetSourceInput, definition: RuntimeToolDefinition
) -> list[ArtifactActionInput]:
    if item.inputs and definition.egress == TOOL_EGRESS_ARBITRARY_URL:
        raise ModelRetry(
            f"Source {item.key}: {item.tool_name} can reach any web address, so it can't take "
            "inputs. Set every argument in args."
        )
    return typed_inputs(f"Source {item.key}", definition, item.inputs)


def typed_inputs(
    what: str, definition: RuntimeToolDefinition, inputs: list[LookupInput]
) -> list[ArtifactActionInput]:
    """Gives each input the type of the argument it fills, so an Artifact can pass nothing else.

    `what` names the source or action in a message to the agent, such as "Source orders".
    """
    schema = definition.serialized_input_schema() or {}
    typed: list[ArtifactActionInput] = []
    for field in inputs:
        found = input_type_at(schema, field.name)
        if found is None:
            raise ModelRetry(
                f"{what}: input {field.name} must fill one plain value of "
                f"{definition.name}: text, a number, yes or no, a date, or one of a fixed set. "
                "Name a single value, such as filters.0.value, or set the argument in args."
            )
        kind, options = found
        typed.append(ArtifactActionInput(**field.model_dump(), type=kind, options=options))
        if not typed[-1].accepts(field.example):
            takes = f"one of {', '.join(options)}" if options else kind.replace("_", " ")
            raise ModelRetry(
                f"{what}: the example for {field.name} isn't a value it takes. It takes {takes}."
            )
    return typed


def pick_account(
    what: str,
    definition: RuntimeToolDefinition,
    *,
    account: str | None,
    active: ResolvedActiveContext | None,
) -> ResolvedContextEntry:
    """Returns the one selected account that a source or an action names.

    Raises:
        ModelRetry: When no account fits, or more than one does. It lists the choices.
    """
    entries = active.compatible_entries(definition.integration_binding) if active else ()
    if not entries:
        raise ModelRetry(
            f"{what}: no account for {definition.name} is selected in this conversation."
        )
    if account is not None:
        wanted = account.strip().casefold()
        entries_named = [
            entry
            for entry in entries
            if wanted in {entry.external_id.casefold(), entry.display_name.casefold()}
        ]
    else:
        entries_named = list(entries)
    if len(entries_named) != 1:
        names = ", ".join(f"{entry.display_name} ({entry.external_id})" for entry in entries)
        raise ModelRetry(f"{what}: set account to one of these: {names}.")
    return entries_named[0]


def _sample(read: _AuthorizedRead, answer: Any) -> UntrustedNode:
    text = json.dumps(answer, ensure_ascii=False)
    account = read.entry.external_id if isinstance(read, AuthorizedAccountRead) else "no_account"
    return UntrustedNode(
        source_kind="widget_source",
        source_ref=f"{read.definition.name}:{account}",
        content=text if len(text) <= _SAMPLE_CHARS else f"{text[:_SAMPLE_CHARS]}… (cut short)",
    )
