# apps/api/integrations/google_drive/operations/get_file.py

"""Gets one file's details and who it's shared with."""

import re
from typing import Any

from services.integrations.mcp import McpClient

from ..client import call_drive_tool
from .utils import colleague_email, file_item, invalid_reply, payload_object, timestamp, untrusted

MAX_SHARED_WITH = 100
_ROLE = re.compile(r"^[A-Za-z]{1,32}$")
_GRANTEE_TYPES = frozenset({"user", "group", "domain", "anyone"})
_VISIBILITY = {
    "PUBLIC": "Anyone on the internet can find and open it",
    "UNLISTED": "Anyone with the link can open it",
    "PUBLIC_TO_DOMAIN": "Anyone in the organisation can find and open it",
    "UNLISTED_TO_DOMAIN": "Anyone in the organisation with the link can open it",
    "PRIVATE": "Only people it's shared with can open it",
}


async def get_file(client: McpClient, *, account_id: str, file_id: str) -> dict[str, Any]:
    metadata = payload_object(
        await call_drive_tool(
            client,
            "get_file_metadata",
            {"fileId": file_id, "excludeContentSnippets": True, "includeRichMetadata": True},
            operation="get_file",
        ),
        operation="get_file",
    )
    if metadata.get("id") != file_id:
        raise invalid_reply("get_file")
    permissions = payload_object(
        await call_drive_tool(
            client, "get_file_permissions", {"fileId": file_id}, operation="get_file"
        ),
        operation="get_file",
    ).get("permissions", [])
    if not isinstance(permissions, list):
        raise invalid_reply("get_file")
    shared_with = [
        grantee
        for raw in permissions[:MAX_SHARED_WITH]
        if (grantee := _grantee(raw, file_id=file_id, account_id=account_id)) is not None
    ]
    visibility = metadata.get("visibility")
    return {
        **file_item(metadata, account_id=account_id, operation="get_file"),
        "description": untrusted(file_id, metadata.get("description"), 2_000)
        if isinstance(metadata.get("description"), str)
        else None,
        "created_at": timestamp(metadata.get("createdTime")),
        "last_modified_by": untrusted(file_id, metadata.get("lastModifyingUserName"), 320)
        if isinstance(metadata.get("lastModifyingUserName"), str)
        else None,
        "visibility": _VISIBILITY.get(visibility) if isinstance(visibility, str) else None,
        "shared_with": shared_with,
        "shared_with_truncated": len(permissions) > MAX_SHARED_WITH,
    }


def _grantee(raw: Any, *, file_id: str, account_id: str) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    role = raw.get("role")
    grantee_type = raw.get("type")
    if not isinstance(role, str) or not _ROLE.fullmatch(role) or grantee_type not in _GRANTEE_TYPES:
        return None
    name = raw.get("displayName")
    return {
        "display_name": untrusted(file_id, name, 320) if isinstance(name, str) and name else None,
        # Addresses outside the person's organisation never leave this function.
        "email": colleague_email(raw.get("emailAddress"), account_id),
        "role": role,
        "type": grantee_type,
    }
