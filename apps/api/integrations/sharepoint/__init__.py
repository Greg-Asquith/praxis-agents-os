# apps/api/integrations/sharepoint/__init__.py

"""SharePoint provider manifest contribution."""

from services.integrations.manifest import IntegrationProviderManifest
from services.integrations.microsoft_graph import entra_oauth_config
from services.integrations.plugin import IntegrationProviderPlugin, OAuthClientConfig

from .discover_resources import discover_resources
from .entity_resolvers import SHAREPOINT_DRIVE_ITEM_RESOLVER
from .knowledge_source import KNOWLEDGE_SOURCE
from .settings import sharepoint_settings
from .tools import TOOL_DEFINITIONS

SHAREPOINT_OAUTH_SCOPES = (
    "openid",
    "profile",
    "email",
    "offline_access",
    "User.Read",
    "Files.Read.All",
    "Sites.Read.All",
    "Files.ReadWrite.All",
    "Sites.ReadWrite.All",
)


def oauth_config() -> OAuthClientConfig:
    """Return SharePoint's isolated Entra application configuration."""
    return entra_oauth_config(
        client_id=sharepoint_settings.SHAREPOINT_OAUTH_CLIENT_ID,
        client_secret=sharepoint_settings.SHAREPOINT_OAUTH_CLIENT_SECRET,
        tenant_override=sharepoint_settings.SHAREPOINT_OAUTH_TENANT,
        credential=sharepoint_settings.SHAREPOINT_OAUTH_CREDENTIAL,
    )


PROVIDER = IntegrationProviderPlugin(
    manifest=IntegrationProviderManifest(
        provider_key="sharepoint",
        display_name="SharePoint",
        auth_modes=("oauth",),
        oauth_account_name="Microsoft",
        owner_scope="user",
        oauth_scopes=SHAREPOINT_OAUTH_SCOPES,
        resource_types=("sharepoint_drive",),
        requires_discovery=True,
        connect_help=(
            "Your organization's administrator must configure and approve SharePoint before "
            "you connect."
        ),
        capability_flags=frozenset({"read", "write"}),
        event_delivery="none",
    ),
    discover_resources=discover_resources,
    tool_definitions=TOOL_DEFINITIONS,
    entity_resolvers=(SHAREPOINT_DRIVE_ITEM_RESOLVER,),
    oauth_config=oauth_config,
    knowledge_source=KNOWLEDGE_SOURCE,
)
