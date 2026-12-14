# apps/api/integrations/google_drive/references.py

"""Account-scoped Google Drive file references."""

from typing import ClassVar, Literal

from pydantic import Field

from services.integrations.entity_references import ScopedEntityReference


class GoogleDriveFileReference(ScopedEntityReference):
    entity_kind: Literal["google_drive_file"] = "google_drive_file"
    label: str = Field(default="Google Drive file", min_length=1, max_length=500)
    account_id: str = Field(
        min_length=1, max_length=320, description="The connected Google account's email address."
    )
    file_id: str = Field(min_length=1, max_length=256, pattern=r"^[A-Za-z0-9_-]+$")
    mime_type: str | None = Field(default=None, max_length=255)
    identity_fields: ClassVar[tuple[str, ...]] = (
        *ScopedEntityReference.identity_fields,
        "account_id",
        "file_id",
    )

    @property
    def provider_scope_id(self) -> str:
        return self.account_id

    @property
    def provider_entity_id(self) -> str:
        return self.file_id
