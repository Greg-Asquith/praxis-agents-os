# apps/api/services/home/schemas.py

"""Home widget layout schemas."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from services.artifacts.widgets.schemas import (
    MAX_REFRESH_MINUTES,
    MAX_WIDGET_SOURCES,
    MIN_REFRESH_MINUTES,
    WIDGET_KEY_PATTERN,
    WidgetPrompt,
    WidgetSize,
    WidgetSlot,
    WidgetSourceRead,
)

MAX_HOME_WIDGETS = 12

type _WidgetKey = Annotated[str, Field(pattern=WIDGET_KEY_PATTERN)]


class HomeWidgetEntry(BaseModel):
    """One place in a layout, as a person sends it and as a member or workspace stores it."""

    model_config = ConfigDict(extra="ignore")

    artifact_id: UUID
    size: WidgetSize
    # The person's own rate for every source. Left out, each source keeps the rate it was saved with.
    refresh_minutes: int | None = Field(
        default=None, ge=MIN_REFRESH_MINUTES, le=MAX_REFRESH_MINUTES
    )
    # The choice the person last made on each source's switch.
    options: dict[_WidgetKey, _WidgetKey] = Field(
        default_factory=dict, max_length=MAX_WIDGET_SOURCES
    )


class HomeWidgetsUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[HomeWidgetEntry]


class HomeWidgetAddRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    artifact_id: UUID


class HomeWidgetRead(BaseModel):
    artifact_id: UUID
    title: str
    current_version_id: UUID
    size: WidgetSize
    refresh_minutes: int | None
    options: dict[str, str]
    # Set only for the reader's own conversation, because nobody else can continue it.
    conversation_id: UUID | None
    can_edit: bool
    slots: list[WidgetSlot]
    sources: list[WidgetSourceRead]
    prompts: list[WidgetPrompt]


class HomeWidgetsRead(BaseModel):
    items: list[HomeWidgetRead]
    max_items: int = MAX_HOME_WIDGETS
    # "workspace" while the reader follows the workspace default, "member" once they change it.
    source: Literal["workspace", "member"]
    has_workspace_default: bool
