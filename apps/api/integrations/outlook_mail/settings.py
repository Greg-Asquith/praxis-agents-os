# apps/api/integrations/outlook_mail/settings.py

"""Outlook Mail-owned runtime configuration."""

from typing import Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from services.integrations.microsoft_graph import (
    EntraCredentialMode,
    validate_entra_credential_mode,
)


class OutlookMailSettings(BaseSettings):
    """Environment-backed settings required only by Outlook Mail."""

    OUTLOOK_MAIL_OAUTH_CLIENT_ID: str = ""
    OUTLOOK_MAIL_OAUTH_CLIENT_SECRET: SecretStr = SecretStr("")
    OUTLOOK_MAIL_OAUTH_TENANT: str = ""
    # gcp_federated sends a Google ID token for the service account, so no secret is stored.
    OUTLOOK_MAIL_OAUTH_CREDENTIAL: EntraCredentialMode = "client_secret"
    OUTLOOK_MAIL_ATTACHMENT_MAX_BYTES: int = Field(default=26_214_400, gt=0)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_oauth_credential(self) -> Self:
        validate_entra_credential_mode(
            prefix="OUTLOOK_MAIL",
            credential=self.OUTLOOK_MAIL_OAUTH_CREDENTIAL,
            client_secret=self.OUTLOOK_MAIL_OAUTH_CLIENT_SECRET,
        )
        return self


outlook_mail_settings = OutlookMailSettings()
