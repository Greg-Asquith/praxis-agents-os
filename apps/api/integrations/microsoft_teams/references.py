# apps/api/integrations/microsoft_teams/references.py

"""Scoped Microsoft Teams meeting references."""

from typing import ClassVar, Literal

from pydantic import Field

from services.integrations.entity_references import ScopedEntityReference


class TeamsMeetingReference(ScopedEntityReference):
    """One occurrence of a Teams meeting, addressed by its calendar event."""

    entity_kind: Literal["teams_meeting"] = "teams_meeting"
    account_id: str = Field(min_length=1, max_length=512)
    event_id: str = Field(min_length=1, max_length=512)
    # Shown so a person can tell occurrences apart; the event ID alone selects the meeting.
    start: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")
    identity_fields: ClassVar[tuple[str, ...]] = (
        *ScopedEntityReference.identity_fields,
        "account_id",
        "event_id",
    )

    @property
    def provider_scope_id(self) -> str:
        return self.account_id

    @property
    def provider_entity_id(self) -> str:
        return self.event_id
