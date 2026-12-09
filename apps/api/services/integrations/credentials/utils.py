# apps/api/services/integrations/credentials/utils.py

"""Private helpers shared by integration credential operations."""

import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import SESSION_USER_ID_KEY, SESSION_WORKSPACE_ID_KEY
from core.exceptions.integration import IntegrationError
from models.integrations import ExternalCredential, IntegrationConnection
from services.audit_events import (
    AuditAction,
    AuditActorType,
    AuditResourceType,
    AuditStatus,
    safe_record_independent_operation_audit_event,
)
from services.integrations.connections.transition_connection_status import (
    transition_connection_status,
)
from services.integrations.domain import CONNECTION_STATUS_NEEDS_REAUTH
from services.integrations.utils import record_integration_audit
from services.secrets import delete_secret, destroy_secret_version
from services.secrets.domain import SecretReference, belongs_to_user, belongs_to_workspace

logger = logging.getLogger(__name__)


def resolve_credential_owner(
    db: AsyncSession,
    *,
    provider_key: str,
    owner_user_id: UUID | None,
    owner_workspace_id: UUID | None,
) -> tuple[UUID | None, UUID | None]:
    """Resolve the immutable credential owner from explicit or session context."""
    if (owner_user_id is None) == (owner_workspace_id is None):
        if owner_user_id is not None:
            raise ValueError("Credential ownership must select exactly one owner")
        from services.integrations.manifest import PROVIDER_MANIFESTS

        manifest = PROVIDER_MANIFESTS.get(provider_key)
        if manifest is not None and manifest.owner_scope == "user":
            owner_user_id = db.info.get(SESSION_USER_ID_KEY)
        else:
            owner_workspace_id = db.info.get(SESSION_WORKSPACE_ID_KEY)
    if (owner_user_id is None) == (owner_workspace_id is None):
        raise ValueError("Credential ownership is unavailable from the runtime session")
    return owner_user_id, owner_workspace_id


async def record_refresh_failure(
    db: AsyncSession,
    credential: ExternalCredential,
    connection: IntegrationConnection | None,
    exc: IntegrationError,
    *,
    needs_reauth: bool,
) -> None:
    """Persist typed provider failures in the refresh-owned transaction."""
    credential.refresh_failure_count = (credential.refresh_failure_count or 0) + 1
    error_code = exc.error_code or type(exc).__name__
    credential.last_refresh_error_code = error_code[:64]
    if (
        needs_reauth
        and connection is not None
        and connection.status != CONNECTION_STATUS_NEEDS_REAUTH
    ):
        await transition_connection_status(
            db,
            connection,
            CONNECTION_STATUS_NEEDS_REAUTH,
            reason=exc.error_code or "credential_refresh_failed",
        )
    await db.flush()
    await record_integration_audit(
        db,
        workspace_id=connection.owner_workspace_id if connection else None,
        action=AuditAction.UPDATE,
        resource_type=AuditResourceType.INTEGRATION_CREDENTIAL,
        resource_id=credential.id,
        status=AuditStatus.FAILURE,
        details={
            "provider_key": credential.provider_key,
            "error_code": credential.last_refresh_error_code,
        },
    )


async def release_stored_secret(
    db: AsyncSession,
    *,
    credential_id: UUID,
    ref: SecretReference,
    workspace_id: UUID | None,
    version_only: bool,
    owner_user_id: UUID | None = None,
    actor_id: UUID | None = None,
) -> None:
    """Delete a secret, or one version of it, that only this credential uses.

    Only a secret in its owner's namespace is removed: the person's when given,
    else the workspace's. A refused delete is logged and audited; it never
    undoes the caller's change.
    """
    if owner_user_id is not None:
        if not belongs_to_user(ref, owner_user_id):
            return
    elif workspace_id is None or not belongs_to_workspace(ref, workspace_id):
        return
    if version_only and ref.version in {"latest", "env"}:
        return
    shared = select(ExternalCredential.id).where(
        ExternalCredential.id != credential_id,
        ExternalCredential.deleted.is_(False),
        ExternalCredential.revoked_at.is_(None),
        ExternalCredential.secret_provider == ref.provider,
        ExternalCredential.secret_name == ref.name,
    )
    if version_only:
        shared = shared.where(ExternalCredential.secret_version == ref.version)
    if await db.scalar(shared.limit(1)) is not None:
        return
    release = destroy_secret_version if version_only else delete_secret
    try:
        await release(db, ref, workspace_id=workspace_id, actor_id=actor_id)
    except Exception:
        logger.warning("Failed to remove a stored integration secret", exc_info=True)
        await safe_record_independent_operation_audit_event(
            workspace_id=workspace_id,
            action=AuditAction.DELETE,
            resource_type=AuditResourceType.SECRET_REFERENCE,
            actor_type=AuditActorType.USER if actor_id else AuditActorType.SERVICE,
            actor_id=actor_id,
            requested_by_user_id=actor_id,
            status=AuditStatus.FAILURE,
            details={"reference": ref.render(), "version_only": version_only},
        )
