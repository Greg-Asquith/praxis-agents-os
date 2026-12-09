# apps/api/services/integrations/connections/list_connection_copies.py

"""List the actor's other workspaces that hold a copy of a connection's pasted key."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from models.integrations import ExternalCredential
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.integrations.connections.schemas import ConnectionCopyRead
from services.integrations.connections.utils import (
    REUSABLE_AUTH_MODES,
    find_connection_copies,
    get_visible_connection,
    require_connection_mutation_allowed,
)


async def list_connection_copies(
    db: AsyncSession,
    *,
    connection_id: UUID,
    actor: User,
    workspace: Workspace,
    membership: WorkspaceMembership,
) -> list[ConnectionCopyRead]:
    connection = await get_visible_connection(
        db, connection_id=connection_id, actor=actor, workspace=workspace
    )
    require_connection_mutation_allowed(connection, actor=actor, membership=membership)
    credential = await db.get(ExternalCredential, connection.credential_id)
    if (
        connection.owner_workspace_id is None
        or credential is None
        or credential.deleted
        or credential.revoked_at is not None
        or credential.auth_mode not in REUSABLE_AUTH_MODES
    ):
        return []
    copies = await find_connection_copies(
        actor_id=actor.id, workspace_id=workspace.id, credential=credential
    )
    names = {copy.workspace_id: copy.workspace_name for copy in copies}
    return [
        ConnectionCopyRead(workspace_id=workspace_id, workspace_name=name)
        for workspace_id, name in sorted(names.items(), key=lambda item: item[1].lower())
    ]
