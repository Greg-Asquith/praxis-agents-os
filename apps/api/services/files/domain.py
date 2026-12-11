# apps/api/services/files/domain.py

"""Pydantic contracts for workspace file services."""

import re
from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from services.jobs.domain import JobFailedError
from services.storage.domain import SignedDownload, SignedUpload
from utils.content import ContentScope
from utils.validation import normalize_optional_text

_SHA256_RE = re.compile(r"^[a-fA-F0-9]{64}$")
VIDEO_PROBE_JOB_KIND = "video.probe"
EXTRACT_FILE_MARKDOWN_KIND = "files.extract"


class ExtractionFailedError(JobFailedError):
    """The file's text can't be extracted, and trying again won't change that.

    The message is shown to the user, so it says what to do next.
    """


class ExtractionTimedOutError(Exception):
    """The file's conversion passed its time limit; a busy host can cause that, so it retries."""


class FileUploadRequest(BaseModel):
    """Client-declared metadata used to request a signed file upload."""

    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=128)
    size_bytes: int = Field(ge=1)
    content_hash: str | None = Field(default=None, min_length=64, max_length=64)
    file_id: UUID | None = None
    allow_duplicate_content: bool = False

    @field_validator("filename", "content_type")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Value cannot be blank")
        return normalized

    @field_validator("content_hash")
    @classmethod
    def normalize_content_hash(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if not _SHA256_RE.fullmatch(normalized):
            raise ValueError("content_hash must be a 64-character sha256 hex digest")
        return normalized


class FileUploadGrant(BaseModel):
    """Signed upload grant plus the API confirmation token."""

    upload: SignedUpload
    upload_token: str
    max_size_bytes: int
    expires_at: datetime
    over_soft_limit: bool = False
    file_id: UUID


class FileUploadResult(BaseModel):
    """Request-upload response: either a dedup hit or an upload grant."""

    deduplicated: bool = False
    file: "FileRead | None" = None
    grant: FileUploadGrant | None = None

    @model_validator(mode="after")
    def require_exactly_one_result(self) -> Self:
        has_file = self.file is not None
        has_grant = self.grant is not None
        if has_file == has_grant:
            raise ValueError("Exactly one of file or grant must be populated")
        if self.deduplicated != has_file:
            raise ValueError("deduplicated must match the file result")
        return self


class FileConfirmRequest(BaseModel):
    """Request body for confirming a direct-uploaded workspace file."""

    model_config = ConfigDict(extra="forbid")

    upload_token: str = Field(min_length=1, max_length=4096)
    folder_id: UUID | None = None

    @field_validator("upload_token")
    @classmethod
    def normalize_token(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Upload token cannot be blank")
        return normalized


class PlatformFileConfirmRequest(FileConfirmRequest):
    """Confirms a platform upload and optionally publishes it after processing."""

    publish_when_ready: bool = False


class FileEditRequest(BaseModel):
    """Text edit request for an editable file."""

    model_config = ConfigDict(extra="forbid")

    content: str
    expected_current_revision_id: UUID


class FileUpdateRequest(BaseModel):
    """Metadata update request for a workspace file."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4096)
    folder_id: UUID | None = None

    @field_validator("name", "description")
    @classmethod
    def normalize_optional_text_fields(cls, value: str | None) -> str | None:
        return normalize_optional_text(value)


class FileRestoreRequest(BaseModel):
    """Roll-forward restore request for a prior file revision."""

    model_config = ConfigDict(extra="forbid")

    revision_id: UUID
    expected_current_revision_id: UUID


class FileDownloadRequest(BaseModel):
    """Signed download request for a file revision."""

    revision_id: UUID | None = None
    force_download: bool = True


class VideoMetadata(BaseModel):
    """A video revision as the media renderer measured it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    duration_ms: int = Field(ge=0)
    width: int | None = Field(default=None, gt=0)
    height: int | None = Field(default=None, gt=0)
    fps: float | None = Field(default=None, gt=0)
    video_codec: str | None = Field(default=None, max_length=32)
    has_audio: bool
    audio_codec: str | None = Field(default=None, max_length=32)
    rotation: int = Field(ge=0, lt=360)
    loudness_lufs: float | None = Field(default=None, ge=-99, le=0)


class GenerationProvenance(BaseModel):
    """How a model made a revision; a revision with one is labelled AI-generated."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    route: str = Field(max_length=16)
    media_model: str = Field(max_length=64)
    provider_model: str = Field(max_length=128)
    # The provider's ID for the call, which a later edit can chain from.
    external_id: str | None = Field(default=None, max_length=512)
    task: str = Field(max_length=32)
    # The prompt, or an edit's instruction, as a digest; the text itself isn't kept.
    prompt_digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    # The revision an edit changed.
    source_revision_id: UUID | None = None
    # The images or clips a generation drew on.
    reference_revision_ids: tuple[UUID, ...] | None = None
    aspect_ratio: str | None = Field(default=None, max_length=8)
    resolution: str | None = Field(default=None, max_length=8)
    duration_seconds: int | None = Field(default=None, gt=0)


class FileRead(BaseModel):
    """API representation of a workspace file."""

    id: UUID
    scope: ContentScope
    workspace_id: UUID | None
    is_published: bool
    can_manage_platform: bool = False
    published_revision_id: UUID | None = None
    name: str
    description: str | None = None
    folder_id: UUID | None = None
    folder_name: str | None = None
    category: str
    content_type: str
    extension: str
    size_bytes: int
    content_hash: str
    current_revision_id: UUID
    revision_count: int
    processing_status: str
    processing_error: str | None = None
    video: VideoMetadata | None = None
    # The current revision was made by an image or video model.
    ai_generated: bool = False
    created_at: datetime
    updated_at: datetime


class FileRevisionRead(BaseModel):
    """API representation of an immutable file revision."""

    id: UUID
    revision_number: int
    revision_kind: str
    content_type: str
    size_bytes: int
    content_hash: str
    created_by_user_id: UUID | None = None
    created_by_agent_id: UUID | None = None
    created_by_system: bool
    restored_from_revision_id: UUID | None = None
    created_at: datetime


class FileRevisionContentRead(BaseModel):
    """Text content for an immutable editable file revision."""

    file_id: UUID
    revision_id: UUID
    revision_number: int
    content_type: str
    size_bytes: int
    content_hash: str
    content: str


class FileListResponse(BaseModel):
    """List response for workspace files."""

    files: list[FileRead]
    total: int


class FileFolderCreateRequest(BaseModel):
    """Create one workspace file folder."""

    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4096)


class FileFolderUpdateRequest(BaseModel):
    """Update a workspace file folder."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4096)


class FileFolderRead(BaseModel):
    """API representation of a workspace file folder."""

    id: UUID
    workspace_id: UUID
    name: str
    description: str | None = None
    file_count: int = 0
    total_bytes: int = 0
    created_at: datetime
    updated_at: datetime


class FileFolderListResponse(BaseModel):
    folders: list[FileFolderRead]


class FileMoveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_ids: list[UUID] = Field(min_length=1, max_length=100)
    folder_id: UUID | None = None


class FileMoveResponse(BaseModel):
    files: list[FileRead]


class FileRevisionsListResponse(BaseModel):
    """List response for one file's revisions."""

    revisions: list[FileRevisionRead]
    total: int


class FileDownloadGrant(BaseModel):
    """Signed download grant for a workspace file object."""

    download: SignedDownload
    expires_at: datetime


class FilePreviewGrant(BaseModel):
    """Signed inline preview grant for a workspace file object."""

    preview: SignedDownload
    expires_at: datetime


class FileHtmlViewGrant(BaseModel):
    """Short-lived signed URL that runs one HTML file revision as its own page."""

    url: str
    expires_at: datetime


class FilesUsageResponse(BaseModel):
    """Workspace file storage usage counter."""

    used_bytes: int
    soft_limit_bytes: int
    over_soft_limit: bool


class FilesProcessingSummary(BaseModel):
    """Workspace file processing status counts."""

    pending: int
    processing: int
    ready: int
    error: int
    in_flight_jobs: int


class PlatformFileUpdateRequest(BaseModel):
    """Edits platform File metadata without changing ownership or publication."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4096)

    @field_validator("name", "description")
    @classmethod
    def normalize_optional_text_fields(cls, value: str | None) -> str | None:
        return normalize_optional_text(value)


class PlatformFilePublishRequest(BaseModel):
    """Pins publication to the draft reviewed by the administrator."""

    model_config = ConfigDict(extra="forbid")

    expected_current_revision_id: UUID


class FileCopyRequest(BaseModel):
    """Selects a published revision and retains an identity across copy retries."""

    model_config = ConfigDict(extra="forbid")

    revision_id: UUID
    request_id: UUID
