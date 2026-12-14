# apps/api/integrations/google_drive/operations/copy_file.py

"""Copies one Drive file on Drive's `copy_file`."""

from typing import Any

from services.integrations.http import IntegrationRequestPolicy
from services.integrations.mcp import McpClient, VendorConfirmationAnswer

from ..client import call_drive_tool
from .utils import file_item


def copy_arguments(*, file_id: str, title: str | None, parent_id: str | None) -> dict[str, Any]:
    arguments: dict[str, Any] = {"fileId": file_id}
    if title is not None:
        arguments["title"] = title
    if parent_id is not None:
        arguments["parentId"] = parent_id
    return arguments


async def copy_file(
    client: McpClient,
    *,
    account_id: str,
    arguments: dict[str, Any],
    answer: VendorConfirmationAnswer | None,
) -> dict[str, Any]:
    """Copies the file once, with no retry, and returns the copy as a typed row."""
    data = await call_drive_tool(
        client,
        "copy_file",
        arguments,
        operation="copy_file",
        policy=IntegrationRequestPolicy.MUTATION,
        answer=answer,
    )
    return file_item(data, account_id=account_id, operation="copy_file")
