# apps/api/services/home/schemas.py

"""Home widget layout schemas."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict

from services.artifacts.widgets.schemas import WidgetPrompt, WidgetSize, WidgetSlot

MAX_HOME_WIDGETS = 12


class HomeWidgetEntry(BaseModel):
    """One place in a layout, as a person sends it and as their membership stores it."""

    model_config = ConfigDict(extra="ignore")

    artifact_id: UUID
    size: WidgetSize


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
    # Set only for the reader's own conversation, because nobody else can continue it.
    conversation_id: UUID | None
    can_edit: bool
    slots: list[WidgetSlot]
    prompts: list[WidgetPrompt]


class HomeWidgetsRead(BaseModel):
    items: list[HomeWidgetRead]
    max_items: int = MAX_HOME_WIDGETS
