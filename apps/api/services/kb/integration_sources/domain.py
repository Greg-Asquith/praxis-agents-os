# apps/api/services/kb/integration_sources/domain.py

"""Knowledge Base integration source value objects."""

from dataclasses import dataclass
from typing import Literal

from models.integrations import IntegrationConnection, IntegrationResource
from services.integrations.plugin import IntegrationKnowledgeSourceDefinition

KB_IMPORT_CONTAINER_JOB_KIND = "kb.import_integration_container"
CONTAINER_IMPORT_NOTIFICATION_TYPE = "kb_folder_import_finished"
CONTAINER_SYNC_PAUSED_NOTIFICATION_TYPE = "kb_folder_sync_paused"
SYNCED_CONTAINER_SUBJECT_TYPE = "kb_synced_container"
# Fixed, so the pending-job index keeps at most one waiting check per synced container.
SYNCED_CONTAINER_CHECK_HASH = "kb-synced-container-check"
SYNCED_CONTAINER_READY = "ready"

ContainerImportStopReason = Literal["access_lost", "disconnected", "write_access", "failed"]


@dataclass
class ContainerImportOutcome:
    """What one container import did, as counts of sources."""

    imported: int = 0
    already_imported: int = 0
    # Sources the provider hid as unsupported, plus any the Knowledge Base rejected.
    not_supported: int = 0
    over_limit: int = 0
    # Sources a synced container leaves out because their document was deleted.
    removed: int = 0
    # Set when the walk left containers unread at its depth or page bound.
    incomplete: bool = False
    stop_reason: ContainerImportStopReason | None = None


@dataclass(frozen=True)
class AuthorizedIntegrationKnowledgeSource:
    """One actor-owned resource and its provider source operations."""

    connection: IntegrationConnection
    resource: IntegrationResource
    definition: IntegrationKnowledgeSourceDefinition
