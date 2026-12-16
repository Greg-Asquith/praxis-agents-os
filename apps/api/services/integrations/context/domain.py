# apps/api/services/integrations/context/domain.py

"""Pure active-context domain values shared by selection and runtime layers."""

from dataclasses import dataclass, field, replace
from typing import Literal, Protocol
from uuid import UUID

LIST_AVAILABLE_CONTEXT_TOOL_NAME = "list_available_context"
SET_ACTIVE_CONTEXT_TOOL_NAME = "set_active_context"

UnavailableReason = Literal[
    "connection_needs_credential",
    "connection_needs_reauth",
    "connection_revoked",
    "connection_error",
    "connection_inactive",
    "resource_disabled",
    "resource_removed",
    "dangling",
]


class IntegrationBinding(Protocol):
    """Structural subset needed to match a runtime integration binding."""

    provider_keys: frozenset[str]
    resource_types: frozenset[str]


@dataclass(frozen=True)
class ResolvedContextEntry:
    integration_resource_id: UUID
    provider_key: str
    resource_type: str
    external_id: str
    display_name: str
    connection_id: UUID
    connection_label: str
    connection_status: str
    write_allowed: bool
    is_personal: bool = False
    permissions_metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class UnavailableContextEntry:
    display_name: str
    provider_key: str
    reason: UnavailableReason


@dataclass(frozen=True)
class ResolvedActiveContext:
    source: Literal["conversation", "schedule"] | None = None
    groups: tuple[tuple[UUID, str], ...] = ()
    entries: tuple[ResolvedContextEntry, ...] = ()
    unavailable: tuple[UnavailableContextEntry, ...] = ()
    unselected_provider_keys: tuple[str, ...] = ()
    """Connected providers with no selection, so the agent can ask for one."""
    agent_can_select: bool = False
    """If true, the run has the tools that add an account for an unselected provider."""

    @property
    def is_empty(self) -> bool:
        return not self.entries and not self.unavailable

    def compatible_entries(self, binding: IntegrationBinding) -> tuple[ResolvedContextEntry, ...]:
        return tuple(
            entry
            for entry in self.entries
            if entry.provider_key in binding.provider_keys
            and entry.resource_type in binding.resource_types
        )

    def adding(self, added: "ResolvedActiveContext") -> "ResolvedActiveContext":
        """Returns this context plus `added`, leaving other providers' accounts unchanged.

        An agent adds only where nothing is saved, so an account this context still has for
        an added provider is one that the person cleared during the run. It's dropped.
        """
        providers = {entry.provider_key for entry in (*added.entries, *added.unavailable)}
        return replace(
            self,
            groups=(*self.groups, *added.groups),
            entries=(
                *(entry for entry in self.entries if entry.provider_key not in providers),
                *added.entries,
            ),
            unavailable=(
                *(entry for entry in self.unavailable if entry.provider_key not in providers),
                *added.unavailable,
            ),
            unselected_provider_keys=tuple(
                key for key in self.unselected_provider_keys if key not in providers
            ),
        )


EMPTY_ACTIVE_CONTEXT = ResolvedActiveContext()
