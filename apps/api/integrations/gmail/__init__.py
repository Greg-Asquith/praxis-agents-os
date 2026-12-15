# apps/api/integrations/gmail/__init__.py

"""Gmail provider manifest contribution."""

from services.integrations.google_oauth import GOOGLE_OAUTH_ACCESS_URL, google_oauth_config
from services.integrations.manifest import IntegrationProviderManifest
from services.integrations.plugin import (
    IntegrationMailMergeDefinition,
    IntegrationPreviewDefinition,
    IntegrationProviderPlugin,
    OAuthClientConfig,
)

from .discover_resources import discover_resources
from .entity_resolvers import GMAIL_MESSAGE_RESOLVER
from .operations.send_merge_message import open_merge_sender
from .preview import PREVIEW_OPERATION, fetch_message_preview
from .settings import gmail_settings
from .tools import TOOL_DEFINITIONS

GMAIL_COMPOSE_SCOPE = "https://www.googleapis.com/auth/gmail.compose"


def oauth_config() -> OAuthClientConfig:
    """Return Gmail's isolated Google OAuth application configuration."""
    return google_oauth_config(
        gmail_settings.GMAIL_OAUTH_CLIENT_ID,
        gmail_settings.GMAIL_OAUTH_CLIENT_SECRET,
    )


PROVIDER = IntegrationProviderPlugin(
    manifest=IntegrationProviderManifest(
        provider_key="gmail",
        display_name="Gmail",
        auth_modes=("oauth",),
        oauth_account_name="Google",
        oauth_access_url=GOOGLE_OAUTH_ACCESS_URL,
        owner_scope="user",
        oauth_scopes=(
            "openid",
            "email",
            "https://www.googleapis.com/auth/gmail.readonly",
            "https://www.googleapis.com/auth/gmail.send",
            GMAIL_COMPOSE_SCOPE,
        ),
        capability_flags=frozenset({"read", "write"}),
        resource_types=("gmail_mailbox",),
        requires_discovery=True,
        event_delivery="pubsub_push",
    ),
    discover_resources=discover_resources,
    oauth_config=oauth_config,
    tool_definitions=TOOL_DEFINITIONS,
    entity_resolvers=(GMAIL_MESSAGE_RESOLVER,),
    preview_definitions=(
        IntegrationPreviewDefinition(
            kind="gmail_message",
            operation=PREVIEW_OPERATION,
            fetch=fetch_message_preview,
        ),
    ),
    mail_merge=IntegrationMailMergeDefinition(
        open_sender=open_merge_sender, required_scopes=frozenset({GMAIL_COMPOSE_SCOPE})
    ),
)
