# apps/api/services/secrets/authorize_secret_reference.py

"""Authorize a user-resolved secret reference for a workspace or its owner."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.integration import IntegrationValidationError
from models.integrations import ExternalCredential, IntegrationConnection
from services.secrets.domain import (
    USER_SECRET_PREFIX,
    SecretReference,
    belongs_to_user,
    belongs_to_workspace,
)


async def authorize_secret_reference(
    db: AsyncSession,
    ref: SecretReference,
    *,
    workspace_id: UUID | None,
    actor_id: UUID,
) -> None:
    """Allow the actor's own references, workspace references, and same-workspace bindings.

    A person's namespace resolves only for that person, never through a workspace.
    """
    if ref.name.startswith(f"{USER_SECRET_PREFIX}/"):
        if belongs_to_user(ref, actor_id):
            return
        raise IntegrationValidationError(
            "Secret reference belongs to another person",
            provider_key=ref.provider,
            operation="resolve_secret",
        )
    if workspace_id is None:
        raise IntegrationValidationError(
            "Workspace context is required to resolve a user-supplied secret reference",
            provider_key=ref.provider,
            operation="resolve_secret",
        )
    if belongs_to_workspace(ref, workspace_id):
        return

    existing_credential_id = await db.scalar(
        select(ExternalCredential.id)
        .join(
            IntegrationConnection,
            IntegrationConnection.credential_id == ExternalCredential.id,
        )
        .where(
            IntegrationConnection.owner_workspace_id == workspace_id,
            IntegrationConnection.deleted.is_(False),
            ExternalCredential.deleted.is_(False),
            ExternalCredential.secret_provider == ref.provider,
            ExternalCredential.secret_name == ref.name,
        )
        .limit(1)
    )
    if existing_credential_id is None:
        raise IntegrationValidationError(
            "Secret reference is not authorized for this workspace",
            provider_key=ref.provider,
            operation="resolve_secret",
        )
