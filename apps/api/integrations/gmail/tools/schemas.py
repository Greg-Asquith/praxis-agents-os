# apps/api/integrations/gmail/tools/schemas.py

"""Typed Gmail tool-result contracts."""

from pydantic import BaseModel, ConfigDict, Field

from integrations.gmail.references import GmailMessageReference
from services.agents.runtime.untrusted import UntrustedNode
from services.integrations.context.results import (
    IntegrationFanOutEntry,
    IntegrationFanOutOutput,
)

type UntrustedText = str | UntrustedNode


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Address(_StrictModel):
    name: UntrustedText
    address: UntrustedText


class GmailMessage(_StrictModel):
    reference: GmailMessageReference
    subject: UntrustedText
    sender: Address
    to: list[Address] = Field(max_length=50)
    received_at: str | None
    unread: bool


class GmailMessageSummary(GmailMessage):
    snippet: UntrustedText


class GmailSearchData(_StrictModel):
    messages: list[GmailMessageSummary] = Field(max_length=25)
    count: int = Field(ge=0, le=25)


class Attachment(_StrictModel):
    name: UntrustedText
    content_type: str
    size_bytes: int | None = Field(ge=0)
    is_inline: bool


class GmailMessageData(GmailMessage):
    cc: list[Address] = Field(max_length=50)
    body: UntrustedText
    truncated: bool
    attachments: list[Attachment] = Field(max_length=50)


class GmailSendData(_StrictModel):
    message_id: str


class GmailSearchEntry(IntegrationFanOutEntry):
    data: GmailSearchData | None = None


class GmailReadEntry(IntegrationFanOutEntry):
    data: GmailMessageData | None = None


class GmailSendEntry(IntegrationFanOutEntry):
    data: GmailSendData | None = None


class GmailSearchOutput(IntegrationFanOutOutput):
    results: list[GmailSearchEntry]


class GmailReadOutput(IntegrationFanOutOutput):
    results: list[GmailReadEntry]


class GmailSendOutput(IntegrationFanOutOutput):
    results: list[GmailSendEntry]
