# apps/api/integrations/google_ads/__init__.py

"""Google Ads provider manifest contribution."""

from services.integrations.google_oauth import GOOGLE_OAUTH_ACCESS_URL, google_oauth_config
from services.integrations.manifest import IntegrationProviderManifest
from services.integrations.plugin import (
    IntegrationProviderPlugin,
    OAuthClientConfig,
)

from .discover_resources import discover_resources
from .entity_resolvers import (
    GOOGLE_ADS_AD_GROUP_RESOLVER,
    GOOGLE_ADS_AD_RESOLVER,
    GOOGLE_ADS_ASSET_GROUP_RESOLVER,
    GOOGLE_ADS_ASSET_RESOLVER,
    GOOGLE_ADS_AUDIENCE_RESOLVER,
    GOOGLE_ADS_BIDDING_STRATEGY_RESOLVER,
    GOOGLE_ADS_CAMPAIGN_BUDGET_RESOLVER,
    GOOGLE_ADS_CAMPAIGN_RESOLVER,
    GOOGLE_ADS_CONVERSION_ACTION_RESOLVER,
    GOOGLE_ADS_CONVERSION_GOAL_RESOLVER,
    GOOGLE_ADS_KEYWORD_RESOLVER,
    GOOGLE_ADS_LABEL_RESOLVER,
    GOOGLE_ADS_LANGUAGE_RESOLVER,
    GOOGLE_ADS_LOCATION_RESOLVER,
    GOOGLE_ADS_RECOMMENDATION_RESOLVER,
    GOOGLE_ADS_SHARED_SET_RESOLVER,
)
from .preview import GOOGLE_ADS_IMAGE_PREVIEW
from .settings import google_ads_settings
from .tools import TOOL_DEFINITIONS


def oauth_config() -> OAuthClientConfig:
    """Return Google Ads' isolated Google OAuth application configuration."""
    return google_oauth_config(
        google_ads_settings.GOOGLE_ADS_OAUTH_CLIENT_ID,
        google_ads_settings.GOOGLE_ADS_OAUTH_CLIENT_SECRET,
    )


PROVIDER = IntegrationProviderPlugin(
    manifest=IntegrationProviderManifest(
        provider_key="google_ads",
        display_name="Google Ads",
        auth_modes=("oauth", "service_account"),
        oauth_account_name="Google",
        oauth_access_url=GOOGLE_OAUTH_ACCESS_URL,
        owner_scope="workspace",
        oauth_scopes=(
            "openid",
            "email",
            "https://www.googleapis.com/auth/adwords",
        ),
        resource_types=("google_ads_account",),
        requires_discovery=True,
        capability_flags=frozenset({"read", "write", "spend"}),
    ),
    discover_resources=discover_resources,
    oauth_config=oauth_config,
    tool_definitions=TOOL_DEFINITIONS,
    entity_resolvers=(
        GOOGLE_ADS_AD_GROUP_RESOLVER,
        GOOGLE_ADS_AD_RESOLVER,
        GOOGLE_ADS_ASSET_GROUP_RESOLVER,
        GOOGLE_ADS_ASSET_RESOLVER,
        GOOGLE_ADS_AUDIENCE_RESOLVER,
        GOOGLE_ADS_BIDDING_STRATEGY_RESOLVER,
        GOOGLE_ADS_CAMPAIGN_BUDGET_RESOLVER,
        GOOGLE_ADS_CAMPAIGN_RESOLVER,
        GOOGLE_ADS_CONVERSION_ACTION_RESOLVER,
        GOOGLE_ADS_CONVERSION_GOAL_RESOLVER,
        GOOGLE_ADS_KEYWORD_RESOLVER,
        GOOGLE_ADS_LABEL_RESOLVER,
        GOOGLE_ADS_LANGUAGE_RESOLVER,
        GOOGLE_ADS_LOCATION_RESOLVER,
        GOOGLE_ADS_RECOMMENDATION_RESOLVER,
        GOOGLE_ADS_SHARED_SET_RESOLVER,
    ),
    preview_definitions=(GOOGLE_ADS_IMAGE_PREVIEW,),
)
