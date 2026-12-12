# apps/api/services/integrations/connections/remove_connection.py

"""Removes a disconnected account without changing its credentials or audit history."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.integration import IntegrationValidationError
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.audit_events import AuditAction, AuditResourceType
from services.integrations.connections.utils import (
    get_visible_connection,
    require_connection_mutation_allowed,
)
from services.integrations.domain import CONNECTION_STATUS_REVOKED
from services.integrations.utils import record_integration_audit


async def remove_connection(
    db: AsyncSession,
    *,
    connection_id: UUID,
    actor: User,
    workspace: Workspace,
    membership: WorkspaceMembership,
) -> None:
    connection = await get_visible_connection(
        db, connection_id=connection_id, actor=actor, workspace=workspace, for_update=True
    )
    require_connection_mutation_allowed(connection, actor=actor, membership=membership)
    if connection.status != CONNECTION_STATUS_REVOKED:
        raise IntegrationValidationError(
            "Disconnect this account before removing it.", operation="remove_connection"
        )
    connection.soft_delete(deleted_by=actor.id, cascade=False)
    await db.flush()
    await record_integration_audit(
        db,
        workspace_id=connection.owner_workspace_id,
        action=AuditAction.DELETE,
        resource_type=AuditResourceType.INTEGRATION_CONNECTION,
        resource_id=connection.id,
        details={"operation": "remove_connection", "actor_id": str(actor.id)},
    )
