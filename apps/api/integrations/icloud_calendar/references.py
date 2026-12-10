# apps/api/integrations/icloud_calendar/references.py

"""Scoped iCloud Calendar calendar and event references."""

from typing import ClassVar, Literal

from pydantic import Field

from services.integrations.entity_references import ScopedEntityReference


class ICloudCalendarReference(ScopedEntityReference):
    entity_kind: Literal["icloud_calendar"] = "icloud_calendar"
    calendar_id: str = Field(min_length=1, max_length=512, description="Calendar collection path.")
    identity_fields: ClassVar[tuple[str, ...]] = (
        *ScopedEntityReference.identity_fields,
        "calendar_id",
    )

    @property
    def provider_scope_id(self) -> str:
        return self.calendar_id

    @property
    def provider_entity_id(self) -> str:
        return self.calendar_id


class ICloudEventReference(ScopedEntityReference):
    """One event, or one occurrence of a series when `recurrence_id` is set."""

    entity_kind: Literal["icloud_event"] = "icloud_event"
    calendar_id: str = Field(min_length=1, max_length=512, description="Calendar collection path.")
    href: str = Field(min_length=1, max_length=1024)
    uid: str = Field(min_length=1, max_length=500)
    recurrence_id: str | None = Field(
        default=None, max_length=32, description="Original start of the occurrence, in UTC."
    )
    identity_fields: ClassVar[tuple[str, ...]] = (
        *ScopedEntityReference.identity_fields,
        "calendar_id",
        "href",
        "uid",
        "recurrence_id",
    )

    @property
    def provider_scope_id(self) -> str:
        return self.calendar_id

    @property
    def provider_entity_id(self) -> str:
        return f"{self.href}#{self.recurrence_id}" if self.recurrence_id else self.href
