# apps/api/integrations/google_drive/operations/list_folder.py

"""Lists what is directly inside one Drive folder, or the top of My Drive."""

from services.integrations.mcp import McpClient

from ..client import call_drive_tool
from .utils import files_page

MY_DRIVE = "root"


async def list_folder(client: McpClient, *, account_id: str, folder_id: str, limit: int) -> dict:
    # Folder IDs are checked against `[A-Za-z0-9_-]+`, so they need no quoting.
    data = await call_drive_tool(
        client,
        "search_files",
        {
            "query": f"parentId = '{folder_id}' and trashed = false",
            "orderBy": "modifiedTime desc",
            "pageSize": limit,
            "excludeContentSnippets": True,
            "includeRichMetadata": True,
        },
        operation="list_folder",
    )
    return files_page(data, account_id=account_id, limit=limit, operation="list_folder")
