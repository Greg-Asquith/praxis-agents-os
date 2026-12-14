# apps/api/integrations/google_drive/operations/list_recent_files.py

"""Lists the files the person worked on most recently."""

from services.integrations.mcp import McpClient

from ..client import call_drive_tool
from .utils import files_page


async def list_recent_files(client: McpClient, *, account_id: str, limit: int) -> dict:
    data = await call_drive_tool(
        client,
        "list_recent_files",
        {"pageSize": limit, "excludeContentSnippets": True},
        operation="list_recent_files",
    )
    return files_page(data, account_id=account_id, limit=limit, operation="list_recent_files")
