# apps/api/integrations/google_drive/discover_resources.py

"""Discovers the connected Google account and checks that Drive's MCP server works for it."""

from core.exceptions.integration import IntegrationValidationError
from services.integrations.google_workspace_mcp import check_google_connection
from services.integrations.plugin import (
    DiscoveredIntegrationResource,
    IntegrationDiscoveryResult,
)

from .client import PROVIDER_KEY, drive_mcp_client
from .operations.list_recent_files import list_recent_files

DRIVE_FILE_SCOPE = "https://www.googleapis.com/auth/drive.file"


async def discover_resources(
    access_token: str,
    principal_label: str | None = None,
    pacing_key: str = "",
) -> IntegrationDiscoveryResult:
    """Returns one account per grant, degraded with a recovery code when Drive can't be used.

    The token was checked moments earlier, so a 401 that survives the client's retry is
    read as a client without Google's AI agent setting. Its fix ends with reconnecting,
    which also clears a revoked grant.
    """
    account_id = (principal_label or "").strip().lower()
    if "@" not in account_id:
        raise IntegrationValidationError(
            "Google didn't share the account's email address. Reconnect Google Drive.",
            provider_key=PROVIDER_KEY,
            operation="discover_resources",
        )

    async def token(_force: bool) -> str:
        return access_token

    client = drive_mcp_client(token, connection_key=pacing_key)
    reason = await check_google_connection(
        client,
        lambda: list_recent_files(client, account_id=account_id, limit=1),
        connection_key=pacing_key,
    )
    return IntegrationDiscoveryResult(
        resources=(
            DiscoveredIntegrationResource(
                resource_type="google_drive_account",
                external_id=account_id,
                display_name=account_id,
                # Discovery clears this for a grant without `drive.file`, as older grants are.
                writable=True,
                required_write_scopes=(DRIVE_FILE_SCOPE,),
                permissions_metadata={"required_write_scopes": [DRIVE_FILE_SCOPE]},
            ),
        ),
        degraded_reason=reason,
    )
