# apps/api/integrations/google_drive/sheets/client.py

"""Sheets MCP client on a Google Drive connection."""

from typing import Any

from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.google_workspace_mcp import call_google_tool, google_mcp_client
from services.integrations.mcp import McpClient

from ..client import PROVIDER_KEY, connection_access_token
from .pins import SHEETS_MCP_HOST, SHEETS_PINS

PRODUCT = "Google Sheets"
# Google repeats structured data as a text part, so a range needs about twice its JSON.
MAX_REPLY_BYTES = 8 * 1024 * 1024


def sheets_client_for_principal(db, *, actor, workspace, entry: ResolvedContextEntry) -> McpClient:
    """Creates a Sheets client whose token is checked against the actor on every request."""
    return google_mcp_client(
        SHEETS_MCP_HOST,
        connection_access_token(db, actor=actor, workspace=workspace, entry=entry),
        provider_key=PROVIDER_KEY,
        product=PRODUCT,
        connection_key=str(entry.connection_id),
        pins=SHEETS_PINS,
        max_response_bytes=MAX_REPLY_BYTES,
    )


async def call_sheets_tool(
    client: McpClient, vendor_name: str, arguments: dict[str, Any], *, operation: str
) -> Any:
    """Calls one pinned Sheets read and returns its structured data."""
    return await call_google_tool(
        client,
        vendor_name,
        arguments,
        provider_key=PROVIDER_KEY,
        product=PRODUCT,
        operation=operation,
    )
