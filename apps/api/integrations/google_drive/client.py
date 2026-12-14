# apps/api/integrations/google_drive/client.py

"""Drive MCP clients for a person's connection and for discovery."""

from typing import Any

from core.exceptions.integration import IntegrationAuthError
from services.integrations.connections.utils import refresh_oauth_credential
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.credentials import (
    ensure_fresh_credential,
    get_usable_connection_credential,
)
from services.integrations.google_workspace_mcp import call_google_tool, google_mcp_client
from services.integrations.http import IntegrationRequestPolicy
from services.integrations.mcp import AccessTokenFn, McpClient, VendorConfirmationAnswer

from .pins import DRIVE_MCP_HOST, DRIVE_PINS

PROVIDER_KEY = "google_drive"
PRODUCT = "Google Drive"
# Google repeats a download's base64 as a text part, so a 5 MiB image needs about 14 MiB.
MAX_REPLY_BYTES = 16 * 1024 * 1024


def drive_mcp_client(
    access_token: AccessTokenFn,
    *,
    connection_key: str,
    max_response_bytes: int = MAX_REPLY_BYTES,
) -> McpClient:
    """Creates the Drive MCP client for one connection."""
    return google_mcp_client(
        DRIVE_MCP_HOST,
        access_token,
        provider_key=PROVIDER_KEY,
        product=PRODUCT,
        connection_key=connection_key,
        pins=DRIVE_PINS,
        max_response_bytes=max_response_bytes,
    )


def connection_access_token(db, *, actor, workspace, entry: ResolvedContextEntry) -> AccessTokenFn:
    """Returns the connection's token, checked against the actor on every request."""

    async def access_token(force: bool) -> str:
        usable = await get_usable_connection_credential(
            db, connection_id=entry.connection_id, actor=actor, workspace=workspace
        )
        credential = await ensure_fresh_credential(
            db, credential_id=usable.id, refresh_token=refresh_oauth_credential, force=force
        )
        if not credential.access_token:
            raise IntegrationAuthError(
                "The Google Drive connection needs to be reconnected.",
                provider_key=PROVIDER_KEY,
                connection_id=str(entry.connection_id),
                operation="resolve_credential",
                error_code="reconnect_required",
            )
        return credential.access_token

    return access_token


def drive_client_for_principal(
    db,
    *,
    actor,
    workspace,
    entry: ResolvedContextEntry,
    max_response_bytes: int = MAX_REPLY_BYTES,
) -> McpClient:
    """Creates a Drive client whose token is checked against the actor on every request."""
    return drive_mcp_client(
        connection_access_token(db, actor=actor, workspace=workspace, entry=entry),
        connection_key=str(entry.connection_id),
        max_response_bytes=max_response_bytes,
    )


async def call_drive_tool(
    client: McpClient,
    vendor_name: str,
    arguments: dict[str, Any],
    *,
    operation: str,
    policy: IntegrationRequestPolicy = IntegrationRequestPolicy.READ,
    answer: VendorConfirmationAnswer | None = None,
) -> Any:
    """Calls one pinned Drive tool and returns its structured data."""
    return await call_google_tool(
        client,
        vendor_name,
        arguments,
        provider_key=PROVIDER_KEY,
        product=PRODUCT,
        operation=operation,
        policy=policy,
        answer=answer,
    )
