# apps/api/integrations/google_drive/settings.py

"""Google Drive-owned runtime configuration."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class GoogleDriveSettings(BaseSettings):
    """Environment-backed settings required only by the Google Drive provider."""

    GOOGLE_DRIVE_OAUTH_CLIENT_ID: str = ""
    GOOGLE_DRIVE_OAUTH_CLIENT_SECRET: SecretStr = SecretStr("")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


google_drive_settings = GoogleDriveSettings()
