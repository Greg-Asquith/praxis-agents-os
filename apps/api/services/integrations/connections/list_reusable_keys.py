# apps/api/services/integrations/connections/list_reusable_keys.py

"""List pasted keys from the actor's other workspaces that this workspace can reuse."""

from sqlalchemy import exists
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from core.database import maintenance_async_db_session
from models.integrations import ExternalCredential, IntegrationConnection
from models.user import User
from models.workspace import Workspace
from services.integrations.connections.schemas import ReusableKeyRead
from services.integrations.connections.utils import reusable_key_query


async def list_reusable_keys(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    provider_key: str,
) -> list[ReusableKeyRead]:
    held_credential = aliased(ExternalCredential)
    held_connection = aliased(IntegrationConnection)
    held_by_target = exists().where(
        held_connection.credential_id == held_credential.id,
        held_connection.owner_workspace_id == workspace.id,
        held_connection.deleted.is_(False),
        held_credential.deleted.is_(False),
        held_credential.revoked_at.is_(None),
        held_credential.provider_key == provider_key,
        held_credential.principal_fingerprint == ExternalCredential.principal_fingerprint,
    )
    # One row per key: a key held in ten workspaces is offered once, most recent first.
    statement = (
        reusable_key_query(actor_id=actor.id, target_workspace_id=workspace.id)
        .where(IntegrationConnection.provider_key == provider_key, ~held_by_target)
        .order_by(ExternalCredential.principal_fingerprint, IntegrationConnection.created_at.desc())
        .ext(distinct_on(ExternalCredential.principal_fingerprint))
    )
    async with maintenance_async_db_session() as maintenance_db:
        rows = (await maintenance_db.execute(statement)).all()
    keys = [
        ReusableKeyRead(
            source_connection_id=connection.id,
            label=connection.label,
            principal_label=credential.external_principal_label,
            workspace_name=workspace_name,
        )
        for connection, credential, workspace_name in rows
    ]
    return sorted(keys, key=lambda key: (key.workspace_name.lower(), key.label.lower()))
