# apps/api/integrations/microsoft_teams/settings.py

"""Microsoft Teams-owned runtime configuration."""

from typing import Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from services.integrations.microsoft_graph import (
    EntraCredentialMode,
    validate_entra_credential_mode,
)


class MicrosoftTeamsSettings(BaseSettings):
    """Environment-backed settings required only by Microsoft Teams."""

    MICROSOFT_TEAMS_OAUTH_CLIENT_ID: str = ""
    MICROSOFT_TEAMS_OAUTH_CLIENT_SECRET: SecretStr = SecretStr("")
    MICROSOFT_TEAMS_OAUTH_TENANT: str = ""
    # gcp_federated sends a Google ID token for the service account, so no secret is stored.
    MICROSOFT_TEAMS_OAUTH_CREDENTIAL: EntraCredentialMode = "client_secret"
    MICROSOFT_TEAMS_MAX_RANGE_DAYS: int = Field(default=31, ge=1, le=366)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_oauth_credential(self) -> Self:
        validate_entra_credential_mode(
            prefix="MICROSOFT_TEAMS",
            credential=self.MICROSOFT_TEAMS_OAUTH_CREDENTIAL,
            client_secret=self.MICROSOFT_TEAMS_OAUTH_CLIENT_SECRET,
        )
        return self


microsoft_teams_settings = MicrosoftTeamsSettings()
