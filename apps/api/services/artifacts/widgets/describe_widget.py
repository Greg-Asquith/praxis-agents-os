# apps/api/services/artifacts/widgets/describe_widget.py

"""Describes the settings of a widget or an Artifact for a person and for an agent."""

import re
from typing import Any

from services.artifacts.widgets.schemas import (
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


def _describe_source(source: WidgetSource) -> WidgetSourceRead:
    # The registry imports this package through the file tools.
    from services.agents.runtime.tools.registry import get_runtime_tool_definition

    definition = get_runtime_tool_definition(source.tool_name)
    labels = (
        {field.key: field.label for field in definition.presentation.arg_fields}
        if definition is not None
        else {}
    )
    switch = source.switch
    switched = {key for option in switch.options for key in option.args} if switch else set()
    # Every argument is listed, because the person agrees to what they are shown.
    details = [
        WidgetDetail(label=labels.get(key) or _title(key), value=_text(value))
        for key, value in source.args.items()
        if key not in switched and value not in (None, "", [], {})
    ]
    if switch is not None:
        details.append(
            WidgetDetail(
                label=switch.label, value=", ".join(option.label for option in switch.options)
            )
        )
    account = source.account
    return WidgetSourceRead(
        key=source.key,
        label=definition.label if definition is not None else _title(source.tool_name),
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


def describe_live_settings(settings: LiveSettings) -> LiveSettingsRead:
    return LiveSettingsRead(
        slots=settings.slots,
        sources=[_describe_source(source) for source in settings.sources],
        prompts=settings.prompts,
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


def define_artifact_settings(settings: ArtifactSettings) -> ArtifactSettingsDefinition:
    return ArtifactSettingsDefinition(
        slots=settings.slots,
        data_sources=[
            ArtifactSourceDefinition(
                **dict(definition),
                inputs=[
                    WidgetInputDefinition(name=item.name, label=item.label, example=item.example)
                    for item in source.inputs
                ],
            )
            for definition, source in zip(_define_sources(settings), settings.sources, strict=True)
        ],
        prompts=_define_prompts(settings),
    )
