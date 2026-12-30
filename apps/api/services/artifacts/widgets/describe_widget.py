# apps/api/services/artifacts/widgets/describe_widget.py

"""Describes the settings of a widget or an Artifact for a person and for an agent."""

import re
from typing import Any

from services.artifacts.widgets.input_types import ArtifactActionInput
from services.artifacts.widgets.schemas import (
    ArtifactAction,
    ArtifactActionDefinition,
    ArtifactActionRead,
    ArtifactSettings,
    ArtifactSettingsDefinition,
    ArtifactSourceDefinition,
    LiveSettings,
    LiveSettingsRead,
    WidgetDefinition,
    WidgetDetail,
    WidgetInputDefinition,
    WidgetOptionRead,
    WidgetPromptDefinition,
    WidgetRead,
    WidgetSettings,
    WidgetSource,
    WidgetSourceDefinition,
    WidgetSourceRead,
)
from services.integrations.manifest import provider_label

_PERIOD_KEYS = frozenset({"start", "end", "start_date", "end_date"})
_DAYS_AGO = re.compile(r"(\d+)daysAgo")
# Names a tool uses in code, such as add_negative, EXACT_MATCH, or activeUsers.
_CODE_WORD = re.compile(r"[a-z]+(?:_[a-z0-9]+)+|[A-Z]{2,}(?:_[A-Z]+)*|[a-z]+(?:[A-Z][a-z]+)+")
_WORD_START = re.compile(r"_|(?<=[a-z])(?=[A-Z])")


def _title(name: str) -> str:
    """Turns `ad_group` and `adGroup` into Ad Group."""
    return " ".join(part.capitalize() for part in _WORD_START.split(name) if part)


def _text(value: Any) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, list):
        return ", ".join(_text(item) for item in value)
    if isinstance(value, dict):
        if value.get("entity_kind") and value.get("label"):
            return str(value["label"])
        if value and value.keys() <= _PERIOD_KEYS:
            # Stored keys are in alphabetical order, which puts the end first.
            ordered = sorted(value, key=lambda key: key.startswith("end"))
            return " to ".join(_text(value[key]) for key in ordered)
        return "; ".join(
            f"{_title(key)}: {_text(item)}" for key, item in value.items() if item is not None
        )
    text = str(value)
    if days := _DAYS_AGO.fullmatch(text):
        return "1 day ago" if days[1] == "1" else f"{days[1]} days ago"
    return _title(text) if _CODE_WORD.fullmatch(text) else text


def _tool_label_and_details(
    tool_name: str, args: dict[str, Any], *, leave_out: set[str]
) -> tuple[str, list[WidgetDetail]]:
    # The registry imports this package through the file tools.
    from services.agents.runtime.tools.registry import get_runtime_tool_definition

    definition = get_runtime_tool_definition(tool_name)
    labels = (
        {field.key: field.label for field in definition.presentation.arg_fields}
        if definition is not None
        else {}
    )
    # Every argument is listed, because the person agrees to what they are shown.
    details = [
        WidgetDetail(label=labels.get(key) or _title(key), value=_text(value))
        for key, value in args.items()
        if key not in leave_out and value not in (None, "", [], {})
    ]
    return (definition.label if definition is not None else _title(tool_name)), details


def _describe_source(source: WidgetSource) -> WidgetSourceRead:
    switch = source.switch
    switched = {key for option in switch.options for key in option.args} if switch else set()
    label, details = _tool_label_and_details(source.tool_name, source.args, leave_out=switched)
    if switch is not None:
        details.append(
            WidgetDetail(
                label=switch.label, value=", ".join(option.label for option in switch.options)
            )
        )
    account = source.account
    return WidgetSourceRead(
        key=source.key,
        label=label,
        provider_key=account.provider_key if account else None,
        provider_label=provider_label(account.provider_key) if account else None,
        account_id=str(account.integration_resource_id) if account else None,
        account_label=account.display_name if account else None,
        details=details,
        refresh_minutes=source.refresh_minutes,
        switch_label=switch.label if switch else None,
        options=[
            WidgetOptionRead(value=option.value, label=option.label)
            for option in (switch.options if switch else [])
        ],
        inputs=source.inputs,
    )


def _describe_action(action: ArtifactAction) -> ArtifactActionRead:
    tool_label, details = _tool_label_and_details(action.tool_name, action.args, leave_out=set())
    account = action.account
    return ArtifactActionRead(
        key=action.key,
        label=action.label,
        tool_label=tool_label,
        provider_key=account.provider_key if account else None,
        provider_label=provider_label(account.provider_key) if account else None,
        account_id=str(account.integration_resource_id) if account else None,
        account_label=account.display_name if account else None,
        details=details,
        inputs=action.inputs,
    )


def describe_live_settings(settings: LiveSettings) -> LiveSettingsRead:
    artifact = settings if isinstance(settings, ArtifactSettings) else None
    return LiveSettingsRead(
        slots=settings.slots,
        sources=[_describe_source(source) for source in settings.sources],
        prompts=settings.prompts,
        actions=[_describe_action(action) for action in (artifact.actions if artifact else [])],
        model_calls=artifact.model_calls if artifact else [],
    )


def describe_widget(settings: WidgetSettings) -> WidgetRead:
    return WidgetRead(size=settings.size, **dict(describe_live_settings(settings)))


def _define_sources(settings: LiveSettings) -> list[WidgetSourceDefinition]:
    return [
        WidgetSourceDefinition(
            key=source.key,
            tool_name=source.tool_name,
            args=source.args,
            account=source.account.display_name if source.account else None,
            refresh_minutes=source.refresh_minutes,
            switch=source.switch,
        )
        for source in settings.sources
    ]


def _define_prompts(settings: LiveSettings) -> list[WidgetPromptDefinition]:
    return [WidgetPromptDefinition(key=prompt.key, text=prompt.text) for prompt in settings.prompts]


def define_widget(settings: WidgetSettings) -> WidgetDefinition:
    return WidgetDefinition(
        size=settings.size,
        slots=settings.slots,
        sources=_define_sources(settings),
        prompts=_define_prompts(settings),
    )


def _define_inputs(inputs: list[ArtifactActionInput]) -> list[WidgetInputDefinition]:
    return [
        WidgetInputDefinition(name=item.name, label=item.label, example=item.example)
        for item in inputs
    ]


def define_artifact_settings(settings: ArtifactSettings) -> ArtifactSettingsDefinition:
    return ArtifactSettingsDefinition(
        slots=settings.slots,
        data_sources=[
            ArtifactSourceDefinition(
                **dict(definition),
                inputs=_define_inputs(source.inputs),
            )
            for definition, source in zip(_define_sources(settings), settings.sources, strict=True)
        ],
        prompts=_define_prompts(settings),
        actions=[
            ArtifactActionDefinition(
                key=action.key,
                label=action.label,
                tool_name=action.tool_name,
                args=action.args,
                account=action.account.display_name if action.account else None,
                inputs=_define_inputs(action.inputs),
            )
            for action in settings.actions
        ],
        model_calls=settings.model_calls,
    )
