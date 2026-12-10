# apps/api/services/integrations/connections/mark_credential_rejected.py

"""Ask for a new pasted credential after the provider refuses the current one."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_async_db_session_factory, inherit_session_tenant_context
from models.integrations import IntegrationConnection
from services.audit_events import AuditStatus
from services.integrations.connections.transition_connection_status import (
    transition_connection_status,
)
from services.integrations.domain import (
    CONNECTION_STATUS_NEEDS_CREDENTIAL,
    CONNECTION_STATUS_TRANSITIONS,
)


async def mark_credential_rejected(
    source_db: AsyncSession,
    *,
    connection_id: UUID,
    credential_id: UUID,
    audit_workspace_id: UUID,
) -> None:
    """Moves the connection to `needs_credential` in its own committed transaction.

    The caller's transaction may roll back with the failed operation, so the status
    change can't ride on it. A credential replaced since the refusal is left alone.
    """
    session_factory = get_async_db_session_factory()
    async with session_factory() as status_db:
        await inherit_session_tenant_context(status_db, source_db)
        connection = await status_db.scalar(
            select(IntegrationConnection)
            .where(
                IntegrationConnection.id == connection_id,
                IntegrationConnection.credential_id == credential_id,
                IntegrationConnection.deleted.is_(False),
            )
            .with_for_update()
        )
        if connection is not None and CONNECTION_STATUS_NEEDS_CREDENTIAL in (
            CONNECTION_STATUS_TRANSITIONS.get(connection.status, frozenset())
        ):
            await transition_connection_status(
                status_db,
                connection,
                CONNECTION_STATUS_NEEDS_CREDENTIAL,
                reason="provider_credential_rejected",
                audit_status=AuditStatus.FAILURE,
                audit_workspace_id=audit_workspace_id,
            )
        await status_db.commit()
