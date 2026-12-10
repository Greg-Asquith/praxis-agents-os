# apps/api/integrations/icloud_mail/discover_resources.py

"""Check the iCloud Mail login and mirror the mailbox as one resource."""

from core.exceptions.integration import IntegrationValidationError
from services.integrations.plugin import DiscoveredIntegrationResource

from .client import PROVIDER_KEY, ICloudMailClient


async def discover_resources(
    password: str,
    principal_label: str | None = None,
    _pacing_key: str = "",
):
    account = (principal_label or "").strip()
    if not account:
        raise IntegrationValidationError(
            "The iCloud Mail connection has no email address",
            provider_key=PROVIDER_KEY,
            operation="discover_mailbox",
        )
    client = ICloudMailClient(account=account, password=password)
    await client.run("discover_mailbox", lambda _session: None)
    return (
        DiscoveredIntegrationResource(
            resource_type="icloud_mailbox",
            external_id=account,
            display_name=account,
            # Sends go through Apple's SMTP with the same password; reads stay read-only.
            writable=True,
            # Tools log in with the username form that worked here first.
            permissions_metadata={"login_form": client.login_form},
        ),
    )
