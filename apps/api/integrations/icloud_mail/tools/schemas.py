# apps/api/integrations/icloud_mail/tools/schemas.py

"""Typed iCloud Mail tool-result contracts."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from services.agents.runtime.untrusted import UntrustedNode
from services.integrations.context.results import IntegrationFanOutEntry, IntegrationFanOutOutput

from ..references import ICloudMailMessageReference

type UntrustedText = str | UntrustedNode


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Address(_StrictModel):
    name: UntrustedText
    address: UntrustedText


class Message(_StrictModel):
    reference: ICloudMailMessageReference
    subject: UntrustedText
    sender: Address
    to: list[Address] = Field(max_length=50)
    received_at: str | None
    unread: bool
    has_attachments: bool
    size_bytes: int = Field(ge=0)


class SearchData(_StrictModel):
    folder: str
    messages: list[Message] = Field(max_length=25)
    count: int = Field(ge=0, le=25)
    next_before_uid: int | None


class Attachment(_StrictModel):
    name: UntrustedText
    content_type: str
    size_bytes: int | None = Field(ge=0)
    is_inline: bool


class MessageData(Message):
    cc: list[Address] = Field(max_length=50)
    body: UntrustedText
    truncated: bool
    attachments: list[Attachment] = Field(max_length=50)


class Folder(_StrictModel):
    name: str
    special_use: Literal["inbox", "sent", "drafts", "archive", "junk", "trash"] | None
    total_count: int = Field(ge=0)
    unread_count: int = Field(ge=0)


class FoldersData(_StrictModel):
    folders: list[Folder] = Field(max_length=200)


class WriteData(_StrictModel):
    message_id: str
    action: Literal["send", "reply", "draft", "edit_draft"]
    outcome: Literal["applied", "failed", "unverified"]
    error_code: str | None
    detail: str | None
    # The saved draft, for a later edit; absent for sends and when Apple didn't report it.
    draft: ICloudMailMessageReference | None = None


class SearchEntry(IntegrationFanOutEntry):
    data: SearchData | None = None


class MessageEntry(IntegrationFanOutEntry):
    data: MessageData | None = None


class FoldersEntry(IntegrationFanOutEntry):
    data: FoldersData | None = None


class WriteEntry(IntegrationFanOutEntry):
    data: WriteData | None = None


class SearchOutput(IntegrationFanOutOutput):
    results: list[SearchEntry]


class MessageOutput(IntegrationFanOutOutput):
    results: list[MessageEntry]


class FoldersOutput(IntegrationFanOutOutput):
    results: list[FoldersEntry]


class WriteOutput(IntegrationFanOutOutput):
    results: list[WriteEntry]
