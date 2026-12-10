# apps/api/integrations/icloud_mail/folders.py

"""IMAP folder names: modified UTF-7 on the wire (RFC 3501 §5.1.3) and special uses."""

import base64
import re

_SHIFTED = re.compile(r"&([A-Za-z0-9+,]*)-")
_SPECIAL_USE_FLAGS = {
    "\\sent": "sent",
    "\\drafts": "drafts",
    "\\archive": "archive",
    "\\junk": "junk",
    "\\trash": "trash",
}
# iCloud flags only Sent and Trash, so the rest map by Apple's folder names.
_SPECIAL_USE_NAMES = {
    "inbox": "inbox",
    "sent messages": "sent",
    "drafts": "drafts",
    "archive": "archive",
    "junk": "junk",
    "deleted messages": "trash",
}


def decode_folder_name(wire: str) -> str:
    def decode(match: re.Match[str]) -> str:
        encoded = match.group(1)
        if not encoded:
            return "&"
        padded = encoded.replace(",", "/") + "=" * (-len(encoded) % 4)
        return base64.b64decode(padded).decode("utf-16-be")

    return _SHIFTED.sub(decode, wire)


def encode_folder_name(name: str) -> str:
    if name.casefold() == "inbox":
        return "INBOX"
    output: list[str] = []
    pending: list[str] = []

    def flush() -> None:
        if pending:
            encoded = base64.b64encode("".join(pending).encode("utf-16-be")).decode()
            output.append("&" + encoded.rstrip("=").replace("/", ",") + "-")
            pending.clear()

    for character in name:
        if 0x20 <= ord(character) <= 0x7E:
            flush()
            output.append("&-" if character == "&" else character)
        else:
            pending.append(character)
    flush()
    return "".join(output)


def special_use(name: str, flags: list[str]) -> str | None:
    for flag in flags:
        if flag.lower() in _SPECIAL_USE_FLAGS:
            return _SPECIAL_USE_FLAGS[flag.lower()]
    return _SPECIAL_USE_NAMES.get(name.casefold())
