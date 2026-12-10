# apps/api/integrations/icloud_mail/__init__.py

"""iCloud Mail provider manifest contribution."""

from services.integrations.manifest import IntegrationProviderManifest
from services.integrations.plugin import IntegrationPreviewDefinition, IntegrationProviderPlugin

from .discover_resources import discover_resources
from .entity_resolvers import ICLOUD_MAIL_MESSAGE_RESOLVER
from .operations.preview_message import PREVIEW_OPERATION, fetch_message_preview
from .references import MESSAGE_KEY_PATTERN
from .tools import TOOL_DEFINITIONS

PROVIDER = IntegrationProviderPlugin(
    manifest=IntegrationProviderManifest(
        provider_key="icloud_mail",
        display_name="iCloud Mail",
        auth_modes=("api_key",),
        owner_scope="user",
        resource_types=("icloud_mailbox",),
        requires_discovery=True,
        required_form_fields=("account", "app_password"),
        connect_help=(
            "Enter your iCloud Mail address and an app-specific password from "
            "account.apple.com. Only you can use this connection."
        ),
        capability_flags=frozenset({"read", "write"}),
    ),
    discover_resources=discover_resources,
    tool_definitions=TOOL_DEFINITIONS,
    entity_resolvers=(ICLOUD_MAIL_MESSAGE_RESOLVER,),
    preview_definitions=(
        IntegrationPreviewDefinition(
            kind="icloud_mail_message",
            operation=PREVIEW_OPERATION,
            fetch=fetch_message_preview,
            ref_pattern=MESSAGE_KEY_PATTERN,
        ),
    ),
)
