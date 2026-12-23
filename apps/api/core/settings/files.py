# apps/api/core/settings/files.py

"""Upload file size limits & allowed file types."""

from pydantic import Field, field_validator


class FilesSettingsMixin:
    # Public asset serving (shared across storage providers)
    PUBLIC_ASSETS_BASE_URL: str | None = Field(
        default=None,
        description="Base URL for public assets (e.g. https://cdn.example.com). "
        "If not set, uses the storage provider's public URL.",
    )
    PUBLIC_ASSETS_CACHE_CONTROL: str = Field(
        default="public, max-age=31536000, immutable",
        description="Cache-Control for public assets",
    )

    READ_FILE_MAX_CONTENT_BYTES: int = Field(
        default=49152,
        gt=0,
        description="Default maximum UTF-8 byte slice returned by read_file content mode.",
    )
    AVAILABLE_FILES_PROMPT_BUDGET: int = Field(
        default=4000,
        gt=0,
        description="Soft character budget for each of the available-files and datasets prompt blocks.",
    )
    AVAILABLE_FILES_MAX_LISTED: int = Field(
        default=50,
        gt=0,
        description="Maximum conversation-attached files listed in the runtime prompt block.",
    )

    @field_validator("PUBLIC_ASSETS_BASE_URL", mode="before")
    @classmethod
    def normalize_public_assets_base_url(cls, v):
        """Normalize PUBLIC_ASSETS_BASE_URL: treat unset markers as None, require
        an http(s) scheme when set (raising otherwise), and strip trailing slashes."""
        if v is None:
            return None
        if isinstance(v, str):
            s = v.strip()
            if s == "" or s.lower() in ("none", "null", "false", "0"):
                return None
            if not s.startswith(("http://", "https://")):
                raise ValueError("PUBLIC_ASSETS_BASE_URL must start with http:// or https://")
            return s.rstrip("/")
        return None

    # File Upload Limits (in bytes)
    MAX_FILE_SIZE_AVATAR: int = Field(
        default=5242880,
        ge=1048576,
        le=10485760,
        description="Max avatar file size (5MB)",
    )
    MAX_FILE_SIZE_ICON: int = Field(
        default=2097152,
        ge=524288,
        le=5242880,
        description="Max workspace icon file size (2MB)",
    )
    MAX_FILE_SIZE_DOCUMENT: int = Field(
        default=104857600,
        ge=1048576,
        le=262144000,
        description="Max document file size (100MB)",
    )
    MAX_SKILL_DOCUMENTS_PER_SKILL: int = Field(
        default=20,
        ge=1,
        le=100,
        description="Max documents per skill",
    )
    MAX_PENDING_SKILL_DOCUMENT_UPLOADS: int = Field(
        default=20,
        ge=1,
        le=100,
        description="Max unexpired skill-document upload grants per actor and workspace",
    )
    MAX_SKILL_DOC_MARKDOWN_BYTES: int = Field(
        default=2097152,
        ge=65536,
        le=10485760,
        description="Max size of converted skill-document markdown (2MB)",
    )
    FILES_MAX_MARKDOWN_BYTES: int = Field(
        default=2097152,
        ge=65536,
        le=10485760,
        description="Max size of converted workspace-file markdown (2MB)",
    )
    MAX_FILE_SIZE_AGENT_FILE: int = Field(
        default=104857600,
        ge=1048576,
        le=524288000,
        description="Max agent-created file size (100MB)",
    )
    MAX_FILE_SIZE_IMAGE: int = Field(
        default=10485760,
        ge=1048576,
        le=104857600,
        description="Max AI generated image file size (10MB)",
    )
    MAX_FILE_SIZE_VIDEO: int = Field(
        default=104857600,
        ge=1048576,
        le=524288000,
        description="Max video size outside direct workspace uploads, including tool writes (100MB)",
    )
    MAX_FILE_SIZE_AUDIO: int = Field(
        default=104857600,
        ge=1048576,
        le=524288000,
        description="Max audio file size, such as a music track for video clips (100MB)",
    )
    MAX_FILE_SIZE_SOURCE_VIDEO: int = Field(
        default=4294967296,
        ge=1048576,
        le=21474836480,
        description="Max size of a video a person uploads to workspace Files (4GiB)",
    )
    MAX_CHAT_ATTACHMENTS: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Max file attachments per chat message",
    )
    MAX_MULTIMODAL_DOCUMENT_BYTES: int = Field(
        default=20971520,
        ge=1048576,
        le=33554432,
        description="Max PDF attachment size sent to the model as raw bytes (20MB)",
    )
    CHAT_ATTACHMENT_CONVERSION_TIMEOUT_SECONDS: int = Field(
        default=60,
        ge=5,
        le=300,
        description="Seconds allowed for on-demand chat attachment conversion",
    )
    FILES_WORKSPACE_STORAGE_SOFT_LIMIT_BYTES: int = Field(
        default=10737418240,
        ge=1048576,
        description="Soft per-workspace storage limit for workspace files.",
    )
    FILES_UPLOAD_EXPIRY_HOURS: int = Field(
        default=24,
        ge=1,
        le=168,
        description="Hours before an unconfirmed workspace file upload expires.",
    )
    FILES_DELETED_RETENTION_DAYS: int = Field(
        default=30,
        ge=1,
        le=365,
        description="Days to retain soft-deleted workspace files before hard deletion.",
    )
    FILES_SWEEP_INTERVAL_SECONDS: int = Field(
        default=3600,
        ge=60,
        description="Seconds between workspace file retention sweeps.",
    )
    FILES_MAX_TEXT_EDIT_BYTES: int = Field(
        default=2097152,
        ge=1024,
        le=10485760,
        description="Maximum UTF-8 byte size for text file edits submitted in JSON.",
    )

    # File Types
    ALLOWED_IMAGE_TYPES: str = Field(
        default="image/jpeg,image/png,image/webp",
        description="Allowed image MIME types",
    )
    ALLOWED_ICON_TYPES: str = Field(
        default="image/jpeg,image/png,image/webp",
        description="Allowed raster icon MIME types",
    )
    ALLOWED_DOCUMENT_TYPES: str = Field(
        default="application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain,text/markdown",
        description="Allowed document MIME types",
    )

    # File Processing Settings
    ENABLE_IMAGE_PROCESSING: bool = Field(
        default=True, description="Enable automatic image processing and thumbnails"
    )
    AVATAR_SIZE: int = Field(default=512, ge=128, le=1024, description="Avatar image size (square)")
    ICON_SIZE: int = Field(default=256, ge=64, le=512, description="Icon image size (square)")
    THUMBNAIL_SIZES: str = Field(default="128,256", description="Comma-separated thumbnail sizes")
