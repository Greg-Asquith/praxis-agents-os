# apps/api/services/kb/schemas.py

"""Knowledge-base search and document-read contracts."""

import json
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from models.user import User
from services.agents.runtime.untrusted import UntrustedNode
from services.kb.domain import KB_DOCUMENT_TITLE_MAX_CHARS, KB_FRAMED_SOURCE_TYPES
from utils.content import ContentScope, can_manage_platform_content
from utils.pagination import OffsetPage

if TYPE_CHECKING:
    from models.kb import KBDocument


class KBSearchHit(BaseModel):
    """One cited knowledge-base chunk."""

    id: UUID
    document_id: UUID
    scope: ContentScope
    chunk_index: int
    content: str
    context_line: str | None
    char_start: int
    char_end: int
    meta: dict[str, Any]
    pending_embedding: bool
    title: str
    source_type: str
    external_url: str | None
    is_private: bool
    score: float
    sources: list[str]

    @field_serializer("content")
    def serialize_content(self, content: str) -> str | UntrustedNode:
        """Keep external-source provenance structured for browser clients."""
        if self.scope != ContentScope.PLATFORM and self.source_type not in KB_FRAMED_SOURCE_TYPES:
            return content
        return UntrustedNode(
            source_kind="kb",
            source_ref=f"chunk:{self.id}",
            content=content,
        )


class KBSearchResult(BaseModel):
    """Bounded search response with an explicit degradation mode."""

    results: list[KBSearchHit]
    mode: Literal["hybrid", "lexical_fallback"]
    query: str


class KBDocumentRead(BaseModel):
    """Workspace-visible canonical knowledge-base document."""

    id: UUID
    scope: ContentScope
    workspace_id: UUID | None
    is_published: bool
    can_manage_platform: bool = False
    title: str
    concept_id: str | None
    source_type: str
    source_updated_at: datetime | None
    source_sync_status: str | None
    source_synced_at: datetime | None
    status: str
    processing_error: str | None
    processing_attempts: int = Field(default=0, ge=0)
    summary: str | None
    external_url: str | None
    is_private: bool
    chunk_count: int
    content_md: str | None
    meta: dict[str, Any]
    created_by_user_id: UUID | None = None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_document(
        cls, document: "KBDocument", *, actor: User | None = None
    ) -> "KBDocumentRead":
        """Serialize one canonical document model."""
        return cls(
            id=document.id,
            scope=document.scope,
            is_published=document.is_published,
            can_manage_platform=can_manage_platform_content(
                scope=document.scope,
                deleted=document.deleted,
                actor=actor,
            ),
            workspace_id=document.workspace_id,
            title=document.title,
            concept_id=document.concept_id,
            source_type=document.source_type,
            source_updated_at=document.source_updated_at,
            source_sync_status=document.source_sync_status,
            source_synced_at=document.source_synced_at,
            status=document.status,
            processing_error=document.processing_error,
            processing_attempts=document.processing_attempts,
            summary=document.summary,
            external_url=document.external_url,
            is_private=document.is_private,
            chunk_count=document.chunk_count,
            content_md=document.content_md,
            meta=document.meta,
            created_by_user_id=document.created_by_user_id,
            created_at=document.created_at,
            updated_at=document.updated_at,
        )

    @field_serializer("content_md")
    def serialize_content(self, content: str | None) -> str | UntrustedNode | None:
        """Keep external-source provenance structured for browser clients."""
        if content is None or (
            self.scope != ContentScope.PLATFORM and self.source_type not in KB_FRAMED_SOURCE_TYPES
        ):
            return content
        return UntrustedNode(
            source_kind="kb",
            source_ref=f"document:{self.id}",
            content=content,
        )


class KBDocumentListItem(BaseModel):
    """Document metadata for the management list."""

    id: UUID
    scope: ContentScope
    workspace_id: UUID | None
    is_published: bool
    can_manage_platform: bool = False
    title: str
    source_type: str
    source_sync_status: str | None
    source_synced_at: datetime | None
    status: str
    processing_error: str | None
    processing_attempts: int = Field(default=0, ge=0)
    is_private: bool
    chunk_count: int
    created_by_user_id: UUID | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_document(
        cls, document: "KBDocument", *, actor: User | None = None
    ) -> "KBDocumentListItem":
        return cls(
            id=document.id,
            scope=document.scope,
            is_published=document.is_published,
            can_manage_platform=can_manage_platform_content(
                scope=document.scope,
                deleted=document.deleted,
                actor=actor,
            ),
            workspace_id=document.workspace_id,
            title=document.title,
            source_type=document.source_type,
            source_sync_status=document.source_sync_status,
            source_synced_at=document.source_synced_at,
            status=document.status,
            processing_error=document.processing_error,
            processing_attempts=document.processing_attempts,
            is_private=document.is_private,
            chunk_count=document.chunk_count,
            created_by_user_id=document.created_by_user_id,
            created_at=document.created_at,
            updated_at=document.updated_at,
        )


class KBDocumentsListResponse(OffsetPage):
    """Paginated workspace knowledge-document list."""

    documents: list[KBDocumentListItem]


class KBManualDocumentCreateRequest(BaseModel):
    """Create one member-authored markdown document."""

    title: str = Field(min_length=1, max_length=KB_DOCUMENT_TITLE_MAX_CHARS)
    content_md: str = Field(min_length=1)
    is_private: bool = False


class KBUrlDocumentCreateRequest(BaseModel):
    """Create one externally fetched document source."""

    url: str = Field(min_length=1, max_length=2_048)
    title: str = Field(min_length=1, max_length=KB_DOCUMENT_TITLE_MAX_CHARS)
    is_private: bool = False


class KBFileDocumentCreateRequest(BaseModel):
    """Create one document pinned to a workspace file revision."""

    file_id: UUID
    title: str | None = Field(default=None, min_length=1, max_length=KB_DOCUMENT_TITLE_MAX_CHARS)
    is_private: bool = False


class KBIntegrationDocumentCreateRequest(BaseModel):
    """Import one provider-backed document through a personal connection."""

    integration_resource_id: UUID
    source: str | dict[str, Any]
    title: str | None = Field(default=None, min_length=1, max_length=KB_DOCUMENT_TITLE_MAX_CHARS)
    is_private: bool = True


class KBIntegrationSourceBrowseRequest(BaseModel):
    """One page of a provider container's children; a null parent browses the root."""

    integration_resource_id: UUID
    parent: dict[str, Any] | None = None
    cursor: str | None = Field(default=None, min_length=1, max_length=2_000)
    limit: int = Field(default=50, ge=1, le=200)


class KBIntegrationContainer(BaseModel):
    """One provider container, such as a folder, and how its sources are imported."""

    integration_resource_id: UUID
    container: dict[str, Any]
    title: str | None = Field(default=None, min_length=1, max_length=KB_DOCUMENT_TITLE_MAX_CHARS)
    recursive: bool = False
    is_private: bool = True

    @field_validator("container")
    @classmethod
    def bound_container(cls, value: dict[str, Any]) -> dict[str, Any]:
        # The reference is stored on the job, so it is bounded like a browse cursor.
        if len(json.dumps(value)) > 2_000:
            raise ValueError("Container reference is too long")
        return value


class KBIntegrationContainerImportRequest(KBIntegrationContainer):
    """Import every source in one provider container, and optionally keep adding new ones."""

    keep_in_sync: bool = False


class KBIntegrationContainerImportJob(KBIntegrationContainer):
    """One container import as stored on its job."""

    # The membership that asked for the import. A check of a synced container has none.
    membership_id: UUID | None = None
    synced_container_id: UUID | None = None


class KBIntegrationContainerImportQueued(BaseModel):
    """The background job that imports the container."""

    job_id: UUID


class KBSyncedContainerRead(BaseModel):
    """One container whose new sources the caller imports automatically."""

    id: UUID
    integration_resource_id: UUID
    provider_key: str | None
    resource_name: str | None
    title: str | None
    recursive: bool
    is_private: bool
    last_checked_at: datetime | None
    last_status: str
    created_at: datetime


class KBSyncedContainersResponse(BaseModel):
    """The caller's synced containers in the active workspace."""

    items: list[KBSyncedContainerRead]


class KBDocumentUpdateRequest(BaseModel):
    """Editable fields for one knowledge document."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=KB_DOCUMENT_TITLE_MAX_CHARS)
    content_md: str | None = Field(default=None, min_length=1)
    is_private: bool | None = None

    @model_validator(mode="after")
    def require_update(self):
        if not self.model_fields_set:
            raise ValueError("At least one field is required")
        if any(
            field in self.model_fields_set and getattr(self, field) is None
            for field in ("title", "content_md", "is_private")
        ):
            raise ValueError("Knowledge document update fields cannot be null")
        return self


class PlatformKBManualDocumentCreateRequest(BaseModel):
    """Creates a platform-only manual draft."""

    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=KB_DOCUMENT_TITLE_MAX_CHARS)
    content_md: str = Field(min_length=1)


class PlatformKBFileDocumentCreateRequest(BaseModel):
    """Pins a draft to an explicit platform File revision."""

    model_config = ConfigDict(extra="forbid")
    file_id: UUID
    file_revision_id: UUID
    title: str | None = Field(default=None, min_length=1, max_length=KB_DOCUMENT_TITLE_MAX_CHARS)


class PlatformKBDocumentUpdateRequest(BaseModel):
    """Editable platform document fields, excluding ownership and publication."""

    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=KB_DOCUMENT_TITLE_MAX_CHARS)
    content_md: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def require_update(self):
        if not self.model_fields_set or any(
            getattr(self, name) is None for name in self.model_fields_set
        ):
            raise ValueError("Provide at least one non-null update field")
        return self


class PlatformKBDocumentPublishRequest(BaseModel):
    """Publishes the exact ingestion version reviewed by the super admin."""

    model_config = ConfigDict(extra="forbid")
    expected_ingestion_version: str = Field(min_length=1, max_length=36)
