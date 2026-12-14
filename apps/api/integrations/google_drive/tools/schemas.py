# apps/api/integrations/google_drive/tools/schemas.py

"""Typed Google Drive tool results."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from services.agents.runtime.untrusted import UntrustedNode
from services.integrations.context.results import IntegrationFanOutEntry, IntegrationFanOutOutput
from services.integrations.files import FileReference

from ..references import GoogleDriveFileReference


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DriveFile(_StrictModel):
    reference: GoogleDriveFileReference
    name: UntrustedNode
    file_type: str = Field(max_length=40)
    kind: Literal["folder", "document", "spreadsheet", "presentation", "pdf", "image", "file"]
    mime_type: UntrustedNode
    owner: UntrustedNode | None
    modified_at: str | None
    size_bytes: int | None = Field(ge=0)
    web_url: str | None


class DriveFilesData(_StrictModel):
    files: list[DriveFile] = Field(max_length=50)
    count: int = Field(ge=0, le=50)
    has_more: bool


class DriveGrantee(_StrictModel):
    display_name: UntrustedNode | None
    email: str | None
    role: str = Field(max_length=32)
    type: Literal["user", "group", "domain", "anyone"]


class DriveFileDetails(DriveFile):
    description: UntrustedNode | None
    created_at: str | None
    last_modified_by: UntrustedNode | None
    visibility: str | None
    shared_with: list[DriveGrantee] = Field(max_length=100)
    shared_with_truncated: bool


class DrivePost(_StrictModel):
    id: str | None = Field(max_length=128)
    author: UntrustedNode
    text: UntrustedNode


class DriveComment(DrivePost):
    resolved: bool
    replies: list[DrivePost] = Field(max_length=10)


class DriveImage(_StrictModel):
    file_id: str = Field(max_length=64)
    revision_id: str = Field(max_length=64)


class DriveFileText(_StrictModel):
    name: UntrustedNode
    web_url: str | None
    text: UntrustedNode
    truncated: bool
    total_bytes: int = Field(ge=0)
    comments: list[DriveComment] | None = Field(default=None, max_length=50)
    image: DriveImage | None = None


class DriveSavedFile(_StrictModel):
    reference: FileReference
    file_id: UUID
    revision_id: UUID
    name: UntrustedNode
    content_type: str = Field(max_length=255)
    size_bytes: int = Field(ge=0)
    source: DriveFile


class DriveWriteResult(_StrictModel):
    action: Literal["create", "copy"]
    outcome: Literal["applied", "failed", "unverified"]
    file: DriveFile | None
    # Files that match a write whose reply was lost, so the person can check before retrying.
    candidates: list[DriveFile] = Field(max_length=5)
    error_code: str | None = Field(max_length=64)
    detail: str | None = Field(max_length=1000)
    # The answer the person gave when Google asked to confirm, such as "Allow once".
    confirmed_with: str | None = Field(default=None, max_length=120)


class DriveFilesEntry(IntegrationFanOutEntry):
    data: DriveFilesData | None = None


class DriveFilesOutput(IntegrationFanOutOutput):
    results: list[DriveFilesEntry]


class DriveFileDetailsEntry(IntegrationFanOutEntry):
    data: DriveFileDetails | None = None


class DriveFileDetailsOutput(IntegrationFanOutOutput):
    results: list[DriveFileDetailsEntry]


class DriveFileTextEntry(IntegrationFanOutEntry):
    data: DriveFileText | None = None


class DriveFileTextOutput(IntegrationFanOutOutput):
    results: list[DriveFileTextEntry]


class DriveSavedFileEntry(IntegrationFanOutEntry):
    data: DriveSavedFile | None = None


class DriveSavedFileOutput(IntegrationFanOutOutput):
    results: list[DriveSavedFileEntry]


class DriveWriteEntry(IntegrationFanOutEntry):
    data: DriveWriteResult | None = None


class DriveWriteOutput(IntegrationFanOutOutput):
    results: list[DriveWriteEntry]
