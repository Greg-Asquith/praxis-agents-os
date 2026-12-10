# apps/api/integrations/icloud_mail/operations/list_folders.py

"""List iCloud Mail folders with message and unread counts."""

import re
from typing import Any

from ..client import ICloudMailClient, ImapSession
from ..folders import decode_folder_name, special_use

MAX_FOLDERS = 200
_LIST_LINE = re.compile(rb'^\((?P<flags>[^)]*)\) (?:"(?:[^"\\]|\\.)*"|NIL) (?P<name>.*)$')
_MESSAGES = re.compile(rb"\bMESSAGES (\d+)")
_UNSEEN = re.compile(rb"\bUNSEEN (\d+)")


async def list_folders(client: ICloudMailClient) -> dict[str, Any]:
    return await client.run("list_folders", _list_folders)


def _list_folders(session: ImapSession) -> dict[str, Any]:
    folders: list[dict[str, Any]] = []
    for item in session.list_folders():
        parsed = _parse_list_item(item)
        if parsed is None:
            continue
        flags, wire_name = parsed
        # Containers like a parent folder can't be opened, so they hold no messages.
        if "\\noselect" in (flag.lower() for flag in flags):
            continue
        status = session.status(wire_name)
        messages = _MESSAGES.search(status)
        unseen = _UNSEEN.search(status)
        name = decode_folder_name(wire_name)
        folders.append(
            {
                "name": name,
                "special_use": special_use(name, flags),
                "total_count": int(messages.group(1)) if messages else 0,
                "unread_count": int(unseen.group(1)) if unseen else 0,
            }
        )
        if len(folders) == MAX_FOLDERS:
            break
    return {"folders": folders}


def _parse_list_item(item: bytes | tuple[bytes, bytes]) -> tuple[list[str], str] | None:
    line, literal = item if isinstance(item, tuple) else (item, None)
    match = _LIST_LINE.match(line)
    if match is None:
        return None
    raw_name = literal if literal is not None else match.group("name")
    if raw_name.startswith(b'"') and raw_name.endswith(b'"') and len(raw_name) >= 2:
        raw_name = re.sub(rb"\\(.)", rb"\1", raw_name[1:-1])
    flags = match.group("flags").decode("ascii", "replace").split()
    return flags, raw_name.decode("ascii", "replace")
