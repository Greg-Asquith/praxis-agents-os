# apps/api/integrations/sharepoint/settings.py

"""SharePoint-owned runtime configuration."""

from typing import Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from services.integrations.microsoft_graph import (
    EntraCredentialMode,
    validate_entra_credential_mode,
)


class SharePointSettings(BaseSettings):
    """Environment-backed settings required only by SharePoint."""

    SHAREPOINT_OAUTH_CLIENT_ID: str = ""
    SHAREPOINT_OAUTH_CLIENT_SECRET: SecretStr = SecretStr("")
    SHAREPOINT_OAUTH_TENANT: str = ""
    # gcp_federated sends a Google ID token for the service account, so no secret is stored.
    SHAREPOINT_OAUTH_CREDENTIAL: EntraCredentialMode = "client_secret"
    SHAREPOINT_DISCOVERY_MAX_SITES: int = Field(default=50, ge=1, le=200)
    SHAREPOINT_FILE_MAX_DOWNLOAD_BYTES: int = Field(default=52_428_800, ge=1, le=104_857_600)
    SHAREPOINT_FILE_MAX_UPLOAD_BYTES: int = Field(default=52_428_800, ge=1, le=262_144_000)
    SHAREPOINT_FILE_MAX_MARKDOWN_BYTES: int = Field(default=2_097_152, ge=65_536, le=10_485_760)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_oauth_credential(self) -> Self:
        validate_entra_credential_mode(
            prefix="SHAREPOINT",
            credential=self.SHAREPOINT_OAUTH_CREDENTIAL,
            client_secret=self.SHAREPOINT_OAUTH_CLIENT_SECRET,
        )
        return self


sharepoint_settings = SharePointSettings()
