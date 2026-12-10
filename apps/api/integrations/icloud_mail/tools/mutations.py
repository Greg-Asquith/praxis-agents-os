# apps/api/integrations/icloud_mail/tools/mutations.py

"""Strict input contracts for iCloud Mail sends, replies, and drafts."""

from typing import Annotated, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from core.exceptions.general import AppValidationError
from utils.validation import validate_bare_email

from ..operations.send_message import MAX_RECIPIENTS
from ..references import ICloudMailMessageReference


def _address(value: str) -> str:
    value = value.strip()
    try:
        validate_bare_email(value)
    except AppValidationError:
        raise ValueError(
            "Give each recipient as one email address without a name, such as dana@example.com."
        ) from None
    # Apple's SMTP server isn't asked for SMTPUTF8, so addresses stay ASCII.
    if not value.isascii():
        raise ValueError(f"{value} has non-ASCII characters. Use its ASCII form.")
    return value


def _unique(values: list[str]) -> list[str]:
    unique: dict[str, str] = {}
    for value in values:
        unique.setdefault(value.casefold(), value)
    return list(unique.values())


def _text(value: str) -> str:
    if any(ord(char) < 32 and char not in "\n\r\t" for char in value):
        raise ValueError("Text cannot contain control characters.")
    return value


def _single_line(value: str) -> str:
    if any(ord(char) < 32 for char in value):
        raise ValueError("Enter a single line of text.")
    return value


type MailAddress = Annotated[str, Field(strict=True, max_length=320), AfterValidator(_address)]
type Recipients = Annotated[
    list[MailAddress],
    Field(strict=True, min_length=1, max_length=MAX_RECIPIENTS),
    AfterValidator(_unique),
]
type OptionalRecipients = Annotated[
    list[MailAddress], Field(strict=True, max_length=MAX_RECIPIENTS), AfterValidator(_unique)
]
type Subject = Annotated[
    str, Field(strict=True, min_length=1, max_length=998), AfterValidator(_single_line)
]
type MailBody = Annotated[str, Field(strict=True, max_length=50_000), AfterValidator(_text)]


class _StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SendMessageInput(_StrictInput):
    to: Recipients
    subject: Subject
    body_html: MailBody
    cc: OptionalRecipients | None = None
    bcc: OptionalRecipients | None = None


class ReplyInput(_StrictInput):
    message: ICloudMailMessageReference
    body_html: MailBody
    reply_all: bool = False
    # Left out, the reply goes to the original's sender, and with reply_all its other recipients.
    to: Recipients | None = None
    cc: OptionalRecipients | None = None


class CreateDraftInput(_StrictInput):
    to: OptionalRecipients | None = None
    subject: Subject | None = None
    body_html: MailBody = ""
    cc: OptionalRecipients | None = None
    bcc: OptionalRecipients | None = None
    # A reply draft takes the recipients and subject it's missing from this message.
    reply_to: ICloudMailMessageReference | None = None
    reply_all: bool = False

    @model_validator(mode="after")
    def validate_draft(self) -> Self:
        if self.reply_to is None and self.reply_all:
            raise ValueError("Reply All needs a message to reply to.")
        if self.reply_to is None and not (self.to or self.subject or self.body_html.strip()):
            raise ValueError("A draft needs a recipient, a subject, or a message.")
        return self


class EditDraftInput(_StrictInput):
    draft: ICloudMailMessageReference
    # A field left out keeps what the draft already has; an empty list clears recipients.
    to: OptionalRecipients | None = None
    subject: Subject | None = None
    body_html: MailBody | None = None
    cc: OptionalRecipients | None = None
    bcc: OptionalRecipients | None = None

    @property
    def changes(self) -> dict:
        return self.model_dump(exclude={"draft"}, exclude_none=True)

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        if not self.changes:
            raise ValueError("Give at least one part of the draft to change.")
        return self
