# apps/api/integrations/outlook_calendar/settings.py

"""Outlook Calendar-owned runtime configuration."""

from typing import Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from services.integrations.microsoft_graph import (
    EntraCredentialMode,
    validate_entra_credential_mode,
)


class OutlookCalendarSettings(BaseSettings):
    """Environment-backed settings required only by Outlook Calendar."""

    OUTLOOK_CALENDAR_OAUTH_CLIENT_ID: str = ""
    OUTLOOK_CALENDAR_OAUTH_CLIENT_SECRET: SecretStr = SecretStr("")
    OUTLOOK_CALENDAR_OAUTH_TENANT: str = ""
    # gcp_federated sends a Google ID token for the service account, so no secret is stored.
    OUTLOOK_CALENDAR_OAUTH_CREDENTIAL: EntraCredentialMode = "client_secret"
    OUTLOOK_CALENDAR_MAX_RANGE_DAYS: int = Field(default=62, ge=1, le=366)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_oauth_credential(self) -> Self:
        validate_entra_credential_mode(
            prefix="OUTLOOK_CALENDAR",
            credential=self.OUTLOOK_CALENDAR_OAUTH_CREDENTIAL,
            client_secret=self.OUTLOOK_CALENDAR_OAUTH_CLIENT_SECRET,
        )
        return self


outlook_calendar_settings = OutlookCalendarSettings()
