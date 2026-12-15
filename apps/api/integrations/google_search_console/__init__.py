# apps/api/integrations/google_search_console/__init__.py

"""Google Search Console provider manifest contribution."""

from services.integrations.google_oauth import GOOGLE_OAUTH_ACCESS_URL, google_oauth_config
from services.integrations.manifest import IntegrationProviderManifest
from services.integrations.plugin import (
    IntegrationProviderPlugin,
    OAuthClientConfig,
)

from .discover_resources import INDEXING_SCOPE, WEBMASTERS_SCOPE, discover_resources
from .settings import google_search_console_settings
from .tools import TOOL_DEFINITIONS


def _oauth_scopes() -> tuple[str, ...]:
    scopes = ("openid", "email", WEBMASTERS_SCOPE)
    if google_search_console_settings.GOOGLE_SEARCH_CONSOLE_INDEXING_API_ENABLED:
        return (*scopes, INDEXING_SCOPE)
    return scopes


def oauth_config() -> OAuthClientConfig:
    """Return Google Search Console's isolated OAuth application configuration."""
    return google_oauth_config(
        google_search_console_settings.GOOGLE_SEARCH_CONSOLE_OAUTH_CLIENT_ID,
        google_search_console_settings.GOOGLE_SEARCH_CONSOLE_OAUTH_CLIENT_SECRET,
    )


PROVIDER = IntegrationProviderPlugin(
    manifest=IntegrationProviderManifest(
        provider_key="google_search_console",
        display_name="Google Search Console",
        auth_modes=("oauth",),
        oauth_account_name="Google",
        oauth_access_url=GOOGLE_OAUTH_ACCESS_URL,
        owner_scope="workspace",
        oauth_scopes=_oauth_scopes(),
        resource_types=("google_search_console_site",),
        requires_discovery=True,
        connect_help=(
            "Connect an account that can view the Search Console properties agents should use."
        ),
        capability_flags=frozenset({"read", "write"}),
    ),
    discover_resources=discover_resources,
    oauth_config=oauth_config,
    tool_definitions=TOOL_DEFINITIONS,
)
