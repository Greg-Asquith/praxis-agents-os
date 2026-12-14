# apps/api/integrations/google_drive/operations/find_new_files.py

"""Finds files a write may have made when Google's reply to it was lost."""

from datetime import UTC, datetime, timedelta

from services.integrations.mcp import McpClient

from ..client import call_drive_tool
from .utils import files_page, quoted

MAX_CANDIDATES = 5
# Allows for a clock difference between Praxis and Google.
_CLOCK_SLACK = timedelta(minutes=2)


async def find_new_files(
    client: McpClient,
    *,
    account_id: str,
    since: datetime,
    title: str | None,
    parent_id: str | None,
) -> list[dict]:
    """Returns up to five files the person created since `since`, by title and folder if known."""
    after = (since - _CLOCK_SLACK).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    clauses = [f"createdTime >= '{after}'", "creator = 'me'", "trashed = false"]
    if title is not None:
        clauses.append(f"title = '{quoted(title)}'")
    # Folder IDs are checked against `[A-Za-z0-9_-]+`, so they need no quoting.
    if parent_id is not None:
        clauses.append(f"parentId = '{parent_id}'")
    data = await call_drive_tool(
        client,
        "search_files",
        {
            "query": " and ".join(clauses),
            "orderBy": "modifiedTime desc",
            "pageSize": MAX_CANDIDATES,
            "excludeContentSnippets": True,
            "includeRichMetadata": True,
        },
        operation="find_new_files",
    )
    page = files_page(data, account_id=account_id, limit=MAX_CANDIDATES, operation="find_new_files")
    return page["files"]
