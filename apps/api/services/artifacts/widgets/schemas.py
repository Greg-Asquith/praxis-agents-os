# apps/api/services/artifacts/widgets/schemas.py

"""Settings stored with each revision of a widget or of an Artifact that reads data."""

import json
import logging
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from core.exceptions.general import AppValidationError
from models.artifacts import ArtifactRevision
from services.artifacts.widgets.input_types import (
    MAX_SOURCE_INPUTS,
    ArtifactActionInput,
    InputValue,
    place_inputs,
)
from services.integrations.account_reads.domain import AccountReadFailure, AccountReadRefusal
from utils.digests import sha256_text

logger = logging.getLogger(__name__)

WidgetSize = Literal["small", "wide", "large"]
WIDGET_KEY_PATTERN = r"^[a-z][a-z0-9_]{0,31}$"
WIDGET_PROMPT_MAX_LENGTH = 500
MAX_WIDGET_SLOTS = 4
MAX_WIDGET_PROMPTS = 3
MAX_WIDGET_SOURCES = 6
MAX_ARTIFACT_SLOTS = 8
MAX_ARTIFACT_PROMPTS = 6
MAX_ARTIFACT_SOURCES = 12
MAX_ARTIFACT_ACTIONS = 8
MAX_ARTIFACT_MODEL_CALLS = 4
MODEL_CALL_INSTRUCTIONS_MAX_LENGTH = 2_000
MODEL_CALL_TEXT_MAX_LENGTH = 20_000
MAX_SWITCH_OPTIONS = 5
MIN_REFRESH_MINUTES = 15
MAX_REFRESH_MINUTES = 10_080
DEFAULT_REFRESH_MINUTES = 1_440


class WidgetAccount(BaseModel):
    """The one connected account a source reads."""

    model_config = ConfigDict(extra="ignore")

    integration_resource_id: UUID
    provider_key: str
    display_name: str


class WidgetSwitchOption(BaseModel):
    """One named choice. Its args replace top-level arguments of the source."""

    model_config = ConfigDict(extra="ignore")

    value: str = Field(pattern=WIDGET_KEY_PATTERN)
    label: str = Field(min_length=1, max_length=40)
    args: dict[str, Any]


class WidgetSwitch(BaseModel):
    """The one thing a person can change about a source, from a fixed list."""

    model_config = ConfigDict(extra="ignore")

    label: str = Field(min_length=1, max_length=40)
    default: str
    options: list[WidgetSwitchOption] = Field(min_length=2, max_length=MAX_SWITCH_OPTIONS)

    @model_validator(mode="after")
    def _default_is_an_option(self) -> "WidgetSwitch":
        values = [option.value for option in self.options]
        if len(set(values)) != len(values):
            raise ValueError("Give each option of a switch its own value")
        if self.default not in values:
            raise ValueError("default must be the value of one of the options")
        return self


class WidgetSource(BaseModel):
    """One fixed read. The script can ask for it, and change nothing."""

    model_config = ConfigDict(extra="ignore")

    key: str = Field(pattern=WIDGET_KEY_PATTERN)
    tool_name: str
    args: dict[str, Any]
    # None for a tool that reads no connected account, which reads through an Artifact run.
    account: WidgetAccount | None = None
    # Kept with the source, so a restore or another agent's edit doesn't change whose tools count.
    agent_id: UUID
    refresh_minutes: int = Field(
        default=DEFAULT_REFRESH_MINUTES, ge=MIN_REFRESH_MINUTES, le=MAX_REFRESH_MINUTES
    )
    switch: WidgetSwitch | None = None
    # Values an Artifact passes on each read. Such a read is a lookup, and is never saved.
    inputs: list[ArtifactActionInput] = Field(default_factory=list, max_length=MAX_SOURCE_INPUTS)

    @model_validator(mode="after")
    def _inputs_fit(self) -> "WidgetSource":
        if not self.inputs:
            return self
        # Not a ValueError, so the agent reads this message and nothing around it.
        if self.switch is not None:
            raise AppValidationError("A source takes inputs or a switch, not both.")
        if len({item.name for item in self.inputs}) != len(self.inputs):
            raise AppValidationError("Give each input its own name.")
        self.example_args()
        return self

    def option_values(self) -> list[str]:
        """Returns the choices with the default first, or one empty value with no switch."""
        if self.switch is None:
            return [""]
        others = [item.value for item in self.switch.options if item.value != self.switch.default]
        return [self.switch.default, *others]

    def args_for(self, option: str) -> dict[str, Any]:
        """Returns the arguments a value from `option_values` reads with."""
        if self.switch is None:
            return self.args
        return {**self.args, **next(x.args for x in self.switch.options if x.value == option)}

    def args_with(self, values: dict[str, Any]) -> dict[str, Any] | None:
        """Returns the arguments a lookup reads with, or None unless the values fit the inputs."""
        return place_inputs(self.args, self.inputs, values)

    def example_args(self) -> dict[str, Any]:
        """Returns the arguments a lookup reads with once, before the version is saved."""
        args = self.args_with({item.name: item.example for item in self.inputs})
        if args is None:
            raise AppValidationError(
                "Leave each input out of args, and give it an example of its own type. An input "
                "in a list comes straight after the last item that args sets."
            )
        return args

    def answer_hash(self, option: str) -> str:
        """Names what one choice reads, so an answer saved for something else is never shown."""
        account = str(self.account.integration_resource_id) if self.account else None
        reads = [self.tool_name, self.args_for(option), account]
        return sha256_text(json.dumps(reads, sort_keys=True, separators=(",", ":")))


class ArtifactAction(BaseModel):
    """One fixed change. The script can ask for it, and the person approves each one first."""

    model_config = ConfigDict(extra="ignore")

    key: str = Field(pattern=WIDGET_KEY_PATTERN)
    # Names the change on the approval dialog, in the agent's words.
    label: str = Field(min_length=1, max_length=60)
    tool_name: str
    args: dict[str, Any]
    # None for a tool that changes no connected account.
    account: WidgetAccount | None = None
    # Kept with the action, so a restore or another agent's edit doesn't change whose tools count.
    agent_id: UUID
    inputs: list[ArtifactActionInput] = Field(default_factory=list, max_length=MAX_SOURCE_INPUTS)

    @model_validator(mode="after")
    def _inputs_fit(self) -> "ArtifactAction":
        if len({item.name for item in self.inputs}) != len(self.inputs):
            # Not a ValueError, so the agent reads this message and nothing around it.
            raise AppValidationError("Give each input its own name.")
        if self.args_with({item.name: item.example for item in self.inputs}) is None:
            raise AppValidationError(
                "Leave each input out of args, and give it an example of its own type. An input "
                "in a list comes straight after the last item that args sets."
            )
        return self

    def args_with(self, values: dict[str, Any]) -> dict[str, Any] | None:
        """Returns the arguments of the change, or None unless the values fit the inputs."""
        return place_inputs(self.args, self.inputs, values)


class ArtifactModelCall(BaseModel):
    """One fixed request to the workspace's model. The script sends the text to work on."""

    model_config = ConfigDict(extra="ignore")

    key: str = Field(pattern=WIDGET_KEY_PATTERN)
    label: str = Field(
        min_length=1,
        max_length=60,
        description="Names the request for the person, in Title Case, such as Summarise Replies.",
    )
    instructions: str = Field(
        min_length=1,
        max_length=MODEL_CALL_INSTRUCTIONS_MAX_LENGTH,
        description="What the model does with the text the page sends. The page can't change it.",
    )


class WidgetSlot(BaseModel):
    """A named place for data an agent saves. It reads nothing from outside."""

    model_config = ConfigDict(extra="ignore")

    key: str = Field(pattern=WIDGET_KEY_PATTERN)
    description: str = Field(min_length=1, max_length=200)


class WidgetPrompt(BaseModel):
    """A fixed message a button puts in a new conversation. The person sends it, or doesn't."""

    model_config = ConfigDict(extra="ignore")

    key: str = Field(pattern=WIDGET_KEY_PATTERN)
    text: str = Field(min_length=1, max_length=WIDGET_PROMPT_MAX_LENGTH)
    agent_id: UUID | None = None


class LiveSettings(BaseModel):
    """The slots, sources, and prompts one version declares. Each subclass sets its own limits."""

    model_config = ConfigDict(extra="ignore")

    slots: list[WidgetSlot] = Field(default_factory=list)
    sources: list[WidgetSource] = Field(default_factory=list)
    prompts: list[WidgetPrompt] = Field(default_factory=list)

    @model_validator(mode="after")
    def _keys_are_distinct(self) -> "LiveSettings":
        for name, items in (
            ("slot and source", [*self.slots, *self.sources]),
            ("prompt", self.prompts),
        ):
            if len({item.key for item in items}) != len(items):
                # Not a ValueError, so the agent reads this message and nothing around it.
                raise AppValidationError(f"Give each {name} its own key.")
        return self

    def stored(self) -> dict[str, Any] | None:
        """Returns what to save with the version, or None when it declares nothing."""
        return self.model_dump(mode="json", exclude_defaults=True) or None


class WidgetSettings(LiveSettings):
    size: WidgetSize
    slots: list[WidgetSlot] = Field(default_factory=list, max_length=MAX_WIDGET_SLOTS)
    sources: list[WidgetSource] = Field(default_factory=list, max_length=MAX_WIDGET_SOURCES)
    prompts: list[WidgetPrompt] = Field(default_factory=list, max_length=MAX_WIDGET_PROMPTS)

    @model_validator(mode="after")
    def _sources_take_no_inputs(self) -> "WidgetSettings":
        if any(source.inputs for source in self.sources):
            raise AppValidationError("A widget's sources can't take inputs. Use a switch.")
        return self


class ArtifactSettings(LiveSettings):
    """What an HTML Artifact declares. See docs/architecture/artifacts-that-use-tools.md."""

    slots: list[WidgetSlot] = Field(default_factory=list, max_length=MAX_ARTIFACT_SLOTS)
    sources: list[WidgetSource] = Field(default_factory=list, max_length=MAX_ARTIFACT_SOURCES)
    prompts: list[WidgetPrompt] = Field(default_factory=list, max_length=MAX_ARTIFACT_PROMPTS)
    actions: list[ArtifactAction] = Field(default_factory=list, max_length=MAX_ARTIFACT_ACTIONS)
    model_calls: list[ArtifactModelCall] = Field(
        default_factory=list, max_length=MAX_ARTIFACT_MODEL_CALLS
    )

    @model_validator(mode="after")
    def _action_and_model_call_keys_are_distinct(self) -> "ArtifactSettings":
        for name, items in (("action", self.actions), ("model call", self.model_calls)):
            if len({item.key for item in items}) != len(items):
                raise AppValidationError(f"Give each {name} its own key.")
        return self


class WidgetDataRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_id: UUID
    key: str
    # One of the source's own choices. Left out, the person's last choice is used.
    option: str | None = None
    # Reads the account again, unless the saved answer is under a minute old.
    refresh: bool = False


class ArtifactDataRequest(WidgetDataRequest):
    # One value for each input of a lookup, and nothing else. Null for any other key.
    values: dict[str, InputValue] | None = Field(default=None, max_length=MAX_SOURCE_INPUTS)


WidgetDataProblem = (
    Literal["not_on_home", "old_version", "lookup_limit"] | AccountReadRefusal | AccountReadFailure
)


class WidgetDataRead(BaseModel):
    # Both are null when there is nothing to show.
    data: Any | None = None
    saved_at: datetime | None = None
    # Why there is no data, or why `data` is an older answer.
    problem: WidgetDataProblem | None = None
    # Null for a slot, which has no choices and changes only when an agent saves to it.
    option: str | None = None
    refresh_minutes: int | None = None


class ArtifactActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_id: UUID
    key: str
    # One value for each input of the action, and nothing else.
    values: dict[str, InputValue] = Field(default_factory=dict, max_length=MAX_SOURCE_INPUTS)
    # Made by the app for one click. A repeat returns the first request's run and starts no other.
    request_id: UUID


ArtifactActionStatus = Literal[
    # The run has stopped at the tool's approval card.
    "awaiting_approval",
    "running",
    "done",
    "declined",
    # The tool was called and refused the change or failed.
    "failed",
    # The run ended with no answer from the tool. After an approval, the change may have been made.
    "no_result",
    # Nothing was started. `reason` says why.
    "unavailable",
    "limited",
]
ArtifactActionProblem = Literal["old_version", "daily_limit"] | AccountReadRefusal


class ArtifactActionResult(BaseModel):
    """How one change stands. It carries nothing the tool returned."""

    status: ArtifactActionStatus
    # Null when no run was started.
    run_id: UUID | None = None
    reason: ArtifactActionProblem | None = None


class ArtifactModelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_id: UUID
    key: str
    # What the model works on. The instructions are the version's own.
    text: str = Field(min_length=1, max_length=MODEL_CALL_TEXT_MAX_LENGTH)


ArtifactModelStatus = Literal[
    "done",
    # The model was called and gave no answer.
    "failed",
    # No model was called. `reason` says why.
    "unavailable",
    "limited",
]
ArtifactModelProblem = Literal["old_version", "model_off", "daily_limit", "workspace_limit"]


class ArtifactModelResult(BaseModel):
    """The model's answer as text, or why there is none."""

    status: ArtifactModelStatus
    # Null unless the status is `done`.
    text: str | None = None
    reason: ArtifactModelProblem | None = None


class WidgetDetail(BaseModel):
    label: str
    value: str


class WidgetOptionRead(BaseModel):
    value: str
    label: str


class WidgetSourceRead(BaseModel):
    """What one source reads, in words for the person deciding whether to add the widget."""

    key: str
    label: str
    # All four are null for a source that reads no connected account.
    provider_key: str | None
    provider_label: str | None
    # Tells two accounts with the same name apart.
    account_id: str | None
    account_label: str | None
    details: list[WidgetDetail]
    refresh_minutes: int
    switch_label: str | None = None
    options: list[WidgetOptionRead] = Field(default_factory=list)
    # What the Artifact fills in on each read. Such a source is read only when it asks.
    inputs: list[ArtifactActionInput] = Field(default_factory=list)


class ArtifactActionRead(BaseModel):
    """What one action changes, in words for the person who has the Artifact open."""

    key: str
    label: str
    tool_label: str
    # All four are null for a tool that changes no connected account.
    provider_key: str | None
    provider_label: str | None
    account_id: str | None
    account_label: str | None
    details: list[WidgetDetail]
    inputs: list[ArtifactActionInput]


class LiveSettingsRead(BaseModel):
    """A version's settings as the app gets them, without any tool arguments."""

    slots: list[WidgetSlot]
    sources: list[WidgetSourceRead]
    prompts: list[WidgetPrompt]
    # Both are always empty for a widget, which can't ask for a change or ask a model.
    actions: list[ArtifactActionRead] = Field(default_factory=list)
    model_calls: list[ArtifactModelCall] = Field(default_factory=list)


class WidgetRead(LiveSettingsRead):
    size: WidgetSize


class WidgetInputDefinition(BaseModel):
    name: str
    label: str
    example: InputValue


class WidgetSourceDefinition(BaseModel):
    key: str
    tool_name: str
    args: dict[str, Any]
    account: str | None
    refresh_minutes: int
    switch: WidgetSwitch | None


class ArtifactSourceDefinition(WidgetSourceDefinition):
    inputs: list[WidgetInputDefinition]


class ArtifactActionDefinition(BaseModel):
    key: str
    label: str
    tool_name: str
    args: dict[str, Any]
    account: str | None
    inputs: list[WidgetInputDefinition]


class WidgetPromptDefinition(BaseModel):
    key: str
    text: str


class WidgetDefinition(BaseModel):
    """A widget's settings as an agent declares them, so it can change one and send the rest back."""

    size: WidgetSize
    slots: list[WidgetSlot]
    sources: list[WidgetSourceDefinition]
    prompts: list[WidgetPromptDefinition]


class ArtifactSettingsDefinition(BaseModel):
    """An Artifact's settings under the names `create_artifact` and `update_artifact` take."""

    slots: list[WidgetSlot]
    data_sources: list[ArtifactSourceDefinition]
    prompts: list[WidgetPromptDefinition]
    actions: list[ArtifactActionDefinition]
    model_calls: list[ArtifactModelCall]


def _read_settings[T: LiveSettings](revision: ArtifactRevision, model: type[T]) -> T | None:
    if revision.live_settings is None:
        return None
    try:
        return model.model_validate(revision.live_settings)
    except ValidationError:
        # One bad row must not fail a whole list or page.
        logger.warning("Unreadable settings on artifact revision %s", revision.id)
        return None


def read_widget_settings(revision: ArtifactRevision) -> WidgetSettings | None:
    """Returns a widget's stored settings, or None when there are none or they can't be read."""
    return _read_settings(revision, WidgetSettings)


def read_artifact_settings(revision: ArtifactRevision) -> ArtifactSettings | None:
    """Returns an HTML Artifact's stored settings, or None when it has none it can use."""
    return _read_settings(revision, ArtifactSettings)


def read_live_settings(
    revision: ArtifactRevision, *, artifact_type: str
) -> WidgetSettings | ArtifactSettings | None:
    """Returns the settings of a widget or an HTML Artifact. No other type has any."""
    if artifact_type == "widget":
        return read_widget_settings(revision)
    return read_artifact_settings(revision) if artifact_type == "html" else None
