# apps/api/services/integrations/credentials/resolve_personal_password.py

"""Resolve the account and pasted password behind a personal API-key connection."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.integration import IntegrationAuthError
from models.user import User
from models.workspace import Workspace
from services.integrations.connections.mark_credential_rejected import mark_credential_rejected
from services.integrations.credentials.get_usable_connection_credential import (
    get_usable_connection_credential,
)
from services.secrets import resolve_secret
from services.secrets.domain import SecretReference


@dataclass(frozen=True)
class PersonalPassword:
    account: str
    password: str = field(repr=False)
    # Call when the provider refuses the password, so the owner is asked for a new one.
    mark_rejected: Callable[[], Awaitable[None]]


async def resolve_personal_password(
    db: AsyncSession,
    *,
    connection_id: UUID,
    actor: User,
    workspace: Workspace,
    provider_key: str,
    reconnect_message: str,
) -> PersonalPassword:
    """Returns the owner's account and password.

    Raises:
        IntegrationAuthError: With `reconnect_message` when the connection needs a new password.
    """
    reconnect = IntegrationAuthError(
        reconnect_message,
        provider_key=provider_key,
        connection_id=str(connection_id),
        operation="resolve_credential",
        error_code="reconnect_required",
    )
    try:
        credential = await get_usable_connection_credential(
            db, connection_id=connection_id, actor=actor, workspace=workspace
        )
    except IntegrationAuthError:
        raise reconnect from None
    if credential.auth_mode != "api_key" or not credential.external_principal_label:
        raise reconnect
    password = await resolve_secret(
        db,
        SecretReference(
            provider=credential.secret_provider or "",
            name=credential.secret_name or "",
            version=credential.secret_version or "",
        ),
        workspace_id=workspace.id,
        actor_id=actor.id,
    )

    async def mark_rejected() -> None:
        await mark_credential_rejected(
            db,
            connection_id=connection_id,
            credential_id=credential.id,
            audit_workspace_id=workspace.id,
        )

    return PersonalPassword(credential.external_principal_label, password, mark_rejected)
