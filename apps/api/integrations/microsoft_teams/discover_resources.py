# apps/api/integrations/microsoft_teams/discover_resources.py

"""Discover the Teams account represented by a Microsoft Teams grant."""

from services.integrations.http import IntegrationRequestPolicy
from services.integrations.microsoft_graph import (
    MicrosoftGraphClient,
    fixed_access_token,
    graph_string,
    required_graph_string,
)
from services.integrations.plugin import DiscoveredIntegrationResource


async def discover_resources(
    access_token: str,
    principal_label: str | None = None,
    pacing_key: str = "",
) -> tuple[DiscoveredIntegrationResource, ...]:
    client = MicrosoftGraphClient(
        fixed_access_token(access_token),
        provider_key="microsoft_teams",
        pacing_key=pacing_key,
    )
    # Discovery reads only the profile, so a tenant with transcript access off still connects.
    user = await client.get(
        "/me",
        operation="discover_teams_account",
        policy=IntegrationRequestPolicy.READ,
        params={"$select": "id,mail,userPrincipalName"},
    )
    account_id = required_graph_string(user, "id", provider_key="microsoft_teams")
    principal_name = graph_string(user, "userPrincipalName")
    display_name = graph_string(user, "mail") or principal_name or principal_label
    return (
        DiscoveredIntegrationResource(
            resource_type="teams_account",
            external_id=account_id,
            display_name=display_name or "Teams account",
            permissions_metadata=(
                {"user_principal_name": principal_name} if principal_name else None
            ),
        ),
    )
