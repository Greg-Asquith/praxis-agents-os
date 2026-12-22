# apps/api/core/settings/compute.py

"""Compute service settings."""

from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator

from core.settings.isolated_service import normalize_service_url, require_shared_secret


class ComputeSettingsMixin:
    COMPUTE_URL: str | None = Field(
        default=None,
        description=(
            "Base URL of the isolated compute service. Unset runs document and dataset work "
            "in this process's own workers."
        ),
    )
    COMPUTE_AUTH: Literal["google_id_token", "shared_secret", "none"] = Field(
        default="google_id_token",
        description=(
            "How the API authenticates to the compute service: a Google ID token for "
            "Cloud Run IAM, a shared secret on a private network, or none (local only)."
        ),
    )
    COMPUTE_SHARED_SECRET: SecretStr = Field(
        default=SecretStr(""),
        description="Bearer secret the service also holds as RENDERER_SHARED_SECRET.",
    )

    @field_validator("COMPUTE_URL", mode="before")
    @classmethod
    def normalize_compute_url(cls, value):
        return normalize_service_url(value, name="COMPUTE_URL")

    @model_validator(mode="after")
    def validate_compute_shared_secret(self):
        require_shared_secret(
            self.COMPUTE_AUTH, self.COMPUTE_SHARED_SECRET, name="COMPUTE_SHARED_SECRET"
        )
        return self
