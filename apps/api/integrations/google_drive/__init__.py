# apps/api/integrations/google_drive/__init__.py

"""Google Drive provider manifest contribution, on Google's hosted Drive MCP server."""

from services.integrations.manifest import IntegrationProviderManifest
from services.integrations.plugin import (
    IntegrationProviderPlugin,
    OAuthClientConfig,
    OAuthProtocol,
)

from .discover_resources import DRIVE_FILE_SCOPE, discover_resources
from .entity_resolvers import GOOGLE_DRIVE_FILE_RESOLVER
from .settings import google_drive_settings
from .tools import TOOL_DEFINITIONS

GOOGLE_AUTHORIZATION_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
DRIVE_READONLY_SCOPE = "https://www.googleapis.com/auth/drive.readonly"


def oauth_config() -> OAuthClientConfig:
    """Returns the Google OAuth client that Drive, Sheets, Docs, and Slides share."""
    return OAuthClientConfig(
        client_id=google_drive_settings.GOOGLE_DRIVE_OAUTH_CLIENT_ID,
        client_secret=google_drive_settings.GOOGLE_DRIVE_OAUTH_CLIENT_SECRET,
        authorization_url=GOOGLE_AUTHORIZATION_URL,
        token_url=GOOGLE_TOKEN_URL,
        revoke_url=GOOGLE_REVOKE_URL,
        protocol=OAuthProtocol(identity_source="google_userinfo"),
    )


PROVIDER = IntegrationProviderPlugin(
    manifest=IntegrationProviderManifest(
        provider_key="google_drive",
        display_name="Google Drive",
        auth_modes=("oauth",),
        oauth_account_name="Google",
        owner_scope="user",
        oauth_scopes=("openid", "email", DRIVE_READONLY_SCOPE, DRIVE_FILE_SCOPE),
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
