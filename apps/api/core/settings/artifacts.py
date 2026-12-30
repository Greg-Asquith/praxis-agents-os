# apps/api/core/settings/artifacts.py

"""Artifact creation and serving settings."""

from urllib.parse import urlsplit

from pydantic import Field, field_validator


class ArtifactSettingsMixin:
    ARTIFACT_ORIGIN: str = ""
    ARTIFACT_ALLOW_APP_DOMAIN: bool = False
    ARTIFACT_SHARING_ENABLED: bool = False
    ARTIFACT_SHARE_DEFAULT_TTL_DAYS: int = Field(default=7, ge=1, le=30)
    ARTIFACT_SHARE_MAX_TTL_DAYS: int = Field(default=30, ge=1, le=30)
    ARTIFACT_VIEW_URL_TTL_SECONDS: int = Field(default=300, ge=1, le=3600)
    ARTIFACT_MAX_CONTENT_BYTES: int = Field(
        default=10_485_760,
        ge=1024,
        le=10_485_760,
    )
    WIDGET_MAX_CONTENT_BYTES: int = Field(default=262_144, ge=1024, le=1_048_576)
    WIDGET_DATA_MAX_BYTES: int = Field(
        default=262_144,
        ge=1024,
        le=4_194_304,
        description="Largest answer from a connected account that a widget can show.",
    )
    WIDGET_DATA_DAILY_READ_LIMIT: int = Field(
        default=500,
        ge=1,
        description="Reads of connected accounts for widgets, for each person in a workspace.",
    )
    WIDGET_DATA_DAILY_METERED_READ_LIMIT: int = Field(
        default=50,
        ge=1,
        description="Reads with a tool that costs on each call, such as web search, for each "
        "person in a workspace. They count towards WIDGET_DATA_DAILY_READ_LIMIT too.",
    )
    ARTIFACT_ACTION_DAILY_LIMIT: int = Field(
        default=100,
        ge=1,
        description="Changes an Artifact can ask a person to approve, for each person in a "
        "workspace. Each one counts when its approval card is shown.",
    )
    ARTIFACT_MODEL_DAILY_CALL_LIMIT: int = Field(
        default=50,
        ge=1,
        description="Model calls that Artifacts can make for each person in a workspace. Each "
        "one is paid for on the workspace's own model provider account.",
    )
    ARTIFACT_MODEL_WORKSPACE_DAILY_CALL_LIMIT: int = Field(
        default=500,
        ge=1,
        description="Model calls that Artifacts can make for everyone in a workspace together.",
    )
    ARTIFACT_READ_TOOL_MAX_CHARS: int = Field(
        default=50_000,
        ge=1_000,
        description="Maximum text characters returned by the artifact read tool.",
    )

    @field_validator("ARTIFACT_ORIGIN")
    @classmethod
    def validate_artifact_origin(cls, value: str) -> str:
        if not value:
            return ""
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("ARTIFACT_ORIGIN must be an http(s) origin")
        if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
            raise ValueError("ARTIFACT_ORIGIN must not contain a path, query, or fragment")
        return f"{parsed.scheme}://{parsed.netloc}"
