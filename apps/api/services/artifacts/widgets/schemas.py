# apps/api/services/artifacts/widgets/schemas.py

"""Settings stored with each widget revision."""

import logging
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from core.exceptions.general import AppValidationError
from models.artifacts import ArtifactRevision

logger = logging.getLogger(__name__)

WidgetSize = Literal["small", "wide", "large"]
WIDGET_KEY_PATTERN = r"^[a-z][a-z0-9_]{0,31}$"
WIDGET_PROMPT_MAX_LENGTH = 500
MAX_WIDGET_SLOTS = 4
MAX_WIDGET_PROMPTS = 3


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


class WidgetSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    size: WidgetSize
    slots: list[WidgetSlot] = Field(default_factory=list, max_length=MAX_WIDGET_SLOTS)
    prompts: list[WidgetPrompt] = Field(default_factory=list, max_length=MAX_WIDGET_PROMPTS)

    @model_validator(mode="after")
    def _keys_are_distinct(self) -> "WidgetSettings":
        for name, items in (("slot", self.slots), ("prompt", self.prompts)):
            if len({item.key for item in items}) != len(items):
                # Not a ValueError, so the agent reads this message and nothing around it.
                raise AppValidationError(f"Give each {name} its own key.")
        return self

    def stored(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude_defaults=True)


class WidgetDataRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_id: UUID
    key: str


class WidgetDataRead(BaseModel):
    # Both are null until an agent saves something.
    data: Any | None
    saved_at: datetime | None


def read_widget_settings(revision: ArtifactRevision) -> WidgetSettings | None:
    """Returns the stored settings, or None when there are none or they can't be read."""
    if revision.live_settings is None:
        return None
    try:
        return WidgetSettings.model_validate(revision.live_settings)
    except ValidationError:
        # One bad row must not fail a whole list or page.
        logger.warning("Unreadable widget settings on artifact revision %s", revision.id)
        return None
