# apps/api/services/artifacts/schemas.py

"""Artifact API and tool schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from services.agents.runtime.entity_references.domain import ArtifactReference
from services.agents.runtime.untrusted import UntrustedNode
from services.artifacts.widgets.schemas import (
    ArtifactSettingsDefinition,
    LiveSettingsRead,
    WidgetDefinition,
    WidgetPrompt,
    WidgetRead,
    WidgetSize,
    WidgetSlot,
    WidgetSourceRead,
)
from utils.content import ContentScope


class ArtifactToolResult(BaseModel):
    artifact_id: str
    version_id: str
    title: str
    artifact_type: str
    # What the saved version reads and offers. Null for a plain Artifact.
    live_settings: LiveSettingsRead | None = None
    # The start of what each new source returned when it was checked, by key.
    samples: dict[str, UntrustedNode] = Field(default_factory=dict)
    reference: ArtifactReference


class WidgetToolResult(BaseModel):
    artifact_id: str
    version_id: str
    title: str
    size: WidgetSize
    slots: list[WidgetSlot]
    sources: list[WidgetSourceRead]
    prompts: list[WidgetPrompt]
    # The start of what each new source returned when it was checked, by key.
    samples: dict[str, UntrustedNode] = Field(default_factory=dict)
    reference: ArtifactReference


class WidgetDataToolResult(WidgetToolResult):
    # Null for an HTML Artifact, which has no size.
    size: WidgetSize | None = None
    key: str
    saved_at: datetime


class ArtifactToolSummary(BaseModel):
    id: str
    scope: ContentScope
    current_version_id: UUID
    reference: ArtifactReference
    title: str
    artifact_type: str
    version_count: int
    updated_at: datetime
    conversation_id: UUID | None


class ArtifactListToolResult(BaseModel):
    items: list[ArtifactToolSummary]
    total: int
    returned: int


class ArtifactReadToolResult(BaseModel):
    id: str
    scope: ContentScope
    version_id: UUID
    reference: ArtifactReference
    title: str
    artifact_type: str
    revision_number: int
    updated_at: datetime
    content: str | UntrustedNode | None
    truncated: bool
    size_bytes: int
    content_type: str
    widget: WidgetDefinition | None = None
    # An HTML Artifact's data sources, slots, and prompts, when it has any.
    live: ArtifactSettingsDefinition | None = None
    note: str | None = None


class ArtifactVersionRead(BaseModel):
    id: UUID
    created_at: datetime
    created_by_user_id: UUID | None
    created_by_agent_id: UUID | None
    created_by_system: bool
    size_bytes: int
    revision_number: int
    revision_kind: str
    restored_from_revision_id: UUID | None
    # Set for a widget, and for an HTML Artifact that reads data.
    live_settings: WidgetRead | LiveSettingsRead | None = None


class ArtifactBaseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    scope: ContentScope
    workspace_id: UUID | None
    is_published: bool
    can_manage_platform: bool = False
    can_edit: bool = False
    agent_id: UUID | None
    conversation_id: UUID | None
    run_id: UUID | None
    current_version_id: UUID
    artifact_type: str
    # True for an HTML Artifact whose current version has settings. It works only inside the app.
    is_live: bool = False
    title: str
    created_at: datetime
    updated_at: datetime


class ArtifactSummaryRead(ArtifactBaseRead):
    version_count: int


class ArtifactRead(ArtifactBaseRead):
    versions: list[ArtifactVersionRead] = Field(default_factory=list)


class ArtifactListResponse(BaseModel):
    items: list[ArtifactSummaryRead]
    total: int
    limit: int
    offset: int


class ArtifactVersionContentRead(BaseModel):
    content: str | None = None
    content_type: str
    size_bytes: int
    download_url: str | None = None


class ArtifactViewUrl(BaseModel):
    url: str
    expires_at: datetime


class ArtifactUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str
    title: str | None = None


class ArtifactCopyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_id: UUID
    request_id: UUID


class ArtifactShareCreateRequest(BaseModel):
    expires_in_days: int | None = Field(default=None, ge=1)


class ArtifactShareCreated(BaseModel):
    id: UUID
    share_url: str
    token_prefix: str
    expires_at: datetime
    version_id: UUID


class ArtifactShareRead(BaseModel):
    id: UUID
    token_prefix: str
    expires_at: datetime
    version_id: UUID
    created_at: datetime
    created_by_user_id: UUID | None
    creator_display: str | None
    revoked_at: datetime | None
    revoked_by_user_id: UUID | None
    last_accessed_at: datetime | None
    access_count: int


class ArtifactShareListResponse(BaseModel):
    items: list[ArtifactShareRead]
