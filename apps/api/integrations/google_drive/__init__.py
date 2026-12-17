# apps/api/integrations/google_drive/__init__.py

"""Google Drive provider manifest contribution, on Google's hosted Drive MCP server."""

from services.integrations.google_oauth import GOOGLE_OAUTH_ACCESS_URL, google_oauth_config
from services.integrations.manifest import IntegrationProviderManifest
from services.integrations.plugin import (
    IntegrationProviderPlugin,
    OAuthClientConfig,
)

from .discover_resources import DRIVE_FILE_SCOPE, discover_resources
from .entity_resolvers import GOOGLE_DRIVE_FILE_RESOLVER
from .settings import google_drive_settings
from .tools import TOOL_DEFINITIONS

DRIVE_READONLY_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
DOCS_SCOPE = "https://www.googleapis.com/auth/documents"
SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets"
SLIDES_SCOPE = "https://www.googleapis.com/auth/presentations"


def oauth_config() -> OAuthClientConfig:
    """Returns the Google OAuth client that Drive, Sheets, Docs, and Slides share."""
    return google_oauth_config(
        google_drive_settings.GOOGLE_DRIVE_OAUTH_CLIENT_ID,
        google_drive_settings.GOOGLE_DRIVE_OAUTH_CLIENT_SECRET,
    )


PROVIDER = IntegrationProviderPlugin(
    manifest=IntegrationProviderManifest(
        provider_key="google_drive",
        display_name="Google Drive",
        auth_modes=("oauth",),
        oauth_account_name="Google",
        oauth_access_url=GOOGLE_OAUTH_ACCESS_URL,
        owner_scope="user",
        oauth_scopes=(
            "openid",
            "email",
            DRIVE_READONLY_SCOPE,
            DRIVE_FILE_SCOPE,
            DOCS_SCOPE,
            SHEETS_SCOPE,
            SLIDES_SCOPE,
        ),
        capability_flags=frozenset({"read", "write"}),
        resource_types=("google_drive_account",),
        requires_discovery=True,
        connect_help=(
            "Your administrator must turn on Google Drive for agents in Google Cloud before "
            "you connect."
        ),
        event_delivery="none",
    ),
    discover_resources=discover_resources,
    oauth_config=oauth_config,
    tool_definitions=TOOL_DEFINITIONS,
    entity_resolvers=(GOOGLE_DRIVE_FILE_RESOLVER,),
)
