# apps/api/integrations/icloud_mail/references.py

"""Scoped iCloud Mail message references, pinned to the folder's UIDVALIDITY."""

import base64
import binascii
import re
from typing import ClassVar, Literal

from pydantic import Field

from services.integrations.entity_references import ScopedEntityReference

MAX_UID = 2**32 - 1
# "{uidvalidity}-{uid}-{base64url folder}": the preview ref, which the route caps at 512.
MESSAGE_KEY_PATTERN = re.compile(r"([0-9]{1,10})-([0-9]{1,10})-([A-Za-z0-9_-]{1,490})")


class ICloudMailMessageReference(ScopedEntityReference):
    entity_kind: Literal["icloud_mail_message"] = "icloud_mail_message"
    mailbox_id: str = Field(min_length=1, max_length=320, description="iCloud Mail address.")
    folder: str = Field(min_length=1, max_length=500)
    uidvalidity: int = Field(ge=1, le=MAX_UID)
    uid: int = Field(ge=1, le=MAX_UID)
    sender: str | None = Field(default=None, max_length=500)
    date: str | None = Field(default=None, max_length=500)
    identity_fields: ClassVar[tuple[str, ...]] = (
        *ScopedEntityReference.identity_fields,
        "mailbox_id",
        "folder",
        "uidvalidity",
        "uid",
    )

    @property
    def provider_scope_id(self) -> str:
        return self.mailbox_id

    @property
    def provider_entity_id(self) -> str:
        return message_key(self.folder, self.uidvalidity, self.uid)


def message_key(folder: str, uidvalidity: int, uid: int) -> str:
    encoded = base64.urlsafe_b64encode(folder.encode()).decode().rstrip("=")
    return f"{uidvalidity}-{uid}-{encoded}"


def parse_message_key(key: str) -> tuple[str, int, int] | None:
    match = MESSAGE_KEY_PATTERN.fullmatch(key)
    if match is None:
        return None
    uidvalidity, uid, encoded = match.groups()
    try:
        folder = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode()
    except (binascii.Error, UnicodeDecodeError):
        return None
    if not folder or not 1 <= int(uidvalidity) <= MAX_UID or not 1 <= int(uid) <= MAX_UID:
        return None
    return folder, int(uidvalidity), int(uid)
