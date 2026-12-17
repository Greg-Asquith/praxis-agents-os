# apps/api/services/integrations/connections/reuse_workspace_keys.py

"""Copy every pasted key from a workspace the actor manages into a new one."""

import logging
from uuid import UUID

from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import maintenance_async_db_session
from models.integrations import ExternalCredential, IntegrationConnection
from models.user import User
from models.workspace import Workspace
from services.integrations.connections.reuse_connection_key import reuse_connection_key
from services.integrations.connections.schemas import ReusedKeysRead
from services.integrations.connections.utils import reusable_key_query

logger = logging.getLogger(__name__)


async def reuse_workspace_keys(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    source_workspace_id: UUID,
) -> ReusedKeysRead:
    # One copy per key, as the reuse list offers it.
    statement = (
        reusable_key_query(actor_id=actor.id, target_workspace_id=workspace.id)
        .where(IntegrationConnection.owner_workspace_id == source_workspace_id)
        .order_by(ExternalCredential.principal_fingerprint, IntegrationConnection.created_at.desc())
        .ext(distinct_on(ExternalCredential.principal_fingerprint))
    )
    async with maintenance_async_db_session() as maintenance_db:
        sources = [
            (connection.id, connection.label)
            for connection, _credential, _name in (await maintenance_db.execute(statement)).all()
        ]
    copied: list[str] = []
    not_copied: list[str] = []
    for source_connection_id, label in sorted(sources, key=lambda source: source[1].lower()):
        try:
            async with db.begin_nested():
                await reuse_connection_key(
                    db,
                    actor=actor,
                    workspace=workspace,
                    source_connection_id=source_connection_id,
                )
        except Exception:
            logger.warning("Failed to copy an integration key into a new workspace", exc_info=True)
            not_copied.append(label)
            continue
        copied.append(label)
    return ReusedKeysRead(copied=copied, not_copied=not_copied)
