# apps/api/integrations/microsoft_teams/__init__.py

"""Microsoft Teams provider manifest contribution."""

from services.integrations.manifest import IntegrationProviderManifest
from services.integrations.microsoft_graph import entra_oauth_config
from services.integrations.plugin import IntegrationProviderPlugin, OAuthClientConfig

from .discover_resources import discover_resources
from .entity_resolvers import TEAMS_MEETING_RESOLVER
from .settings import microsoft_teams_settings
from .tools import TOOL_DEFINITIONS

# Delegated only, and limited to what the meeting tools read.
MICROSOFT_TEAMS_OAUTH_SCOPES = (
    "openid",
    "profile",
    "email",
    "offline_access",
    "User.Read",
    "Calendars.Read",
    "OnlineMeetings.Read",
    "OnlineMeetingTranscript.Read.All",
    "OnlineMeetingArtifact.Read.All",
)


def oauth_config() -> OAuthClientConfig:
    """Return Microsoft Teams' isolated Entra application configuration."""
    return entra_oauth_config(
        client_id=microsoft_teams_settings.MICROSOFT_TEAMS_OAUTH_CLIENT_ID,
        client_secret=microsoft_teams_settings.MICROSOFT_TEAMS_OAUTH_CLIENT_SECRET,
        tenant_override=microsoft_teams_settings.MICROSOFT_TEAMS_OAUTH_TENANT,
        credential=microsoft_teams_settings.MICROSOFT_TEAMS_OAUTH_CREDENTIAL,
    )


PROVIDER = IntegrationProviderPlugin(
    manifest=IntegrationProviderManifest(
        provider_key="microsoft_teams",
        display_name="Microsoft Teams",
        auth_modes=("oauth",),
        oauth_account_name="Microsoft",
        owner_scope="user",
        oauth_scopes=MICROSOFT_TEAMS_OAUTH_SCOPES,
        resource_types=("teams_account",),
        requires_discovery=True,
        connect_help=(
            "Your organisation's administrator must set up and approve Microsoft Teams before "
            "you connect. For meeting transcripts, they must also let apps read transcripts "
            "in the Teams meeting settings."
        ),
        capability_flags=frozenset({"read"}),
        event_delivery="none",
    ),
    discover_resources=discover_resources,
    oauth_config=oauth_config,
    tool_definitions=TOOL_DEFINITIONS,
    entity_resolvers=(TEAMS_MEETING_RESOLVER,),
)
