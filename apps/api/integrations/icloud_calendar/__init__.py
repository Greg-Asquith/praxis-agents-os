# apps/api/integrations/icloud_calendar/__init__.py

"""iCloud Calendar provider manifest contribution."""

from services.integrations.manifest import IntegrationProviderManifest
from services.integrations.plugin import IntegrationProviderPlugin

from .discover_resources import discover_resources
from .entity_resolvers import ICLOUD_CALENDAR_RESOLVER, ICLOUD_EVENT_RESOLVER
from .tools import TOOL_DEFINITIONS

PROVIDER = IntegrationProviderPlugin(
    manifest=IntegrationProviderManifest(
        provider_key="icloud_calendar",
        display_name="iCloud Calendar",
        auth_modes=("api_key",),
        owner_scope="user",
        resource_types=("icloud_calendar",),
        requires_discovery=True,
        required_form_fields=("account", "app_password"),
        connect_help=(
            "Enter your Apple Account email and an app-specific password from "
            "account.apple.com. Only you can use this connection."
        ),
        capability_flags=frozenset({"read", "write"}),
    ),
    discover_resources=discover_resources,
    tool_definitions=TOOL_DEFINITIONS,
    entity_resolvers=(ICLOUD_CALENDAR_RESOLVER, ICLOUD_EVENT_RESOLVER),
)
