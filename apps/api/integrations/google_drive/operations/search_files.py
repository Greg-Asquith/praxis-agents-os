# apps/api/integrations/google_drive/operations/search_files.py

"""Searches the connected Drive by words in each file's title or text."""

from typing import Literal

from services.integrations.mcp import McpClient

from ..client import call_drive_tool
from .utils import GOOGLE_FOLDER_TYPE, files_page

type DriveFileType = Literal["any", "document", "spreadsheet", "presentation", "pdf", "folder"]

_TYPE_CLAUSES: dict[str, tuple[str, ...]] = {
    "document": (
        "application/vnd.google-apps.document",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/msword",
    ),
    "spreadsheet": (
        "application/vnd.google-apps.spreadsheet",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "text/csv",
    ),
    "presentation": (
        "application/vnd.google-apps.presentation",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ),
    "pdf": ("application/pdf",),
    "folder": (GOOGLE_FOLDER_TYPE,),
}


def drive_query(text: str, file_type: DriveFileType) -> str:
    """Builds Google's structured query, so the agent's words never become query syntax."""
    clauses = [f"fullText contains '{_quoted(text)}'", "trashed = false"]
    if file_type != "any":
        types = " or ".join(f"mimeType = '{mime}'" for mime in _TYPE_CLAUSES[file_type])
        clauses.append(f"({types})")
    return " and ".join(clauses)


async def search_files(
    client: McpClient, *, account_id: str, text: str, file_type: DriveFileType, limit: int
) -> dict:
    data = await call_drive_tool(
        client,
        "search_files",
        {
            "query": drive_query(text, file_type),
            "pageSize": limit,
            "excludeContentSnippets": True,
            "includeRichMetadata": True,
        },
        operation="search_files",
    )
    return files_page(data, account_id=account_id, limit=limit, operation="search_files")


def _quoted(text: str) -> str:
    return " ".join(text.split()).replace("\\", "\\\\").replace("'", "\\'")
