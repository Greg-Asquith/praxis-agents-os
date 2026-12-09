# apps/api/services/integrations/connections/reuse_connection_key.py

"""Copy a pasted key from another workspace the actor manages into this one."""

import logging
from dataclasses import dataclass
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from core.database import maintenance_async_db_session, tenant_context
from core.exceptions.integration import IntegrationNotFoundError
from models.integrations import IntegrationConnection
from models.user import User
from models.workspace import Workspace
from services.audit_events import (
    AuditAction,
    AuditActorType,
    AuditResourceType,
    safe_record_operation_audit_event,
)
from services.integrations.connections.schemas import ConnectionRead
from services.integrations.connections.utils import connection_to_read, reusable_key_query
from services.integrations.credentials import (
    parse_google_service_account_json,
    store_secret_reference_credential,
)
from services.integrations.discovery import enqueue_discovery
from services.integrations.domain import (
    CONNECTION_STATUS_ACTIVE,
    CONNECTION_STATUS_DISCOVERY_PENDING,
)
from services.integrations.manifest import PROVIDER_MANIFESTS
from services.secrets import delete_secret, resolve_secret, write_secret
from services.secrets.domain import SecretReference

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _SourceKey:
    connection_id: UUID
    workspace_id: UUID
    provider_key: str
    label: str
    auth_mode: str
    reference: SecretReference
    principal_fingerprint: str
    principal_label: str | None


async def reuse_connection_key(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    source_connection_id: UUID,
) -> ConnectionRead:
    source = await _load_source_key(
        actor=actor, workspace=workspace, source_connection_id=source_connection_id
    )
    manifest = PROVIDER_MANIFESTS.get(source.provider_key)
    if manifest is None or source.auth_mode not in manifest.auth_modes:
        raise _not_found()

    # The value stays in memory between the source read and the target write.
    value = await resolve_secret(db, source.reference, workspace_id=source.workspace_id)
    service_account_email = None
    if source.auth_mode == "service_account":
        service_account_email = parse_google_service_account_json(
            value, provider_key=source.provider_key
        ).client_email
    reference = await write_secret(
        db,
        name=f"integrations-{source.provider_key}-{uuid4().hex}",
        value=value,
        workspace_id=workspace.id,
        actor_id=actor.id,
    )
    try:
        connection = await _create_connection(
            db,
            actor=actor,
            workspace=workspace,
            source=source,
            reference=reference,
            service_account_email=service_account_email,
            requires_discovery=manifest.requires_discovery,
        )
        await _record_reuse_audits(
            db,
            actor=actor,
            workspace=workspace,
            source=source,
            connection=connection,
            connection_reference=reference,
        )
        return await connection_to_read(db, connection, include_credential=True)
    except Exception:
        try:
            await delete_secret(db, reference, workspace_id=workspace.id, actor_id=actor.id)
        except Exception:
            logger.warning("Failed to clean up an unreferenced integration secret", exc_info=True)
        raise


async def _load_source_key(
    *, actor: User, workspace: Workspace, source_connection_id: UUID
) -> _SourceKey:
    statement = reusable_key_query(actor_id=actor.id, target_workspace_id=workspace.id).where(
        IntegrationConnection.id == source_connection_id
    )
    async with maintenance_async_db_session() as maintenance_db:
        row = (await maintenance_db.execute(statement)).first()
        if row is None:
            raise _not_found()
        connection, credential, _workspace_name = row
        return _SourceKey(
            connection_id=connection.id,
            workspace_id=connection.owner_workspace_id,
            provider_key=connection.provider_key,
            label=connection.label,
            auth_mode=credential.auth_mode,
            reference=SecretReference(
                provider=credential.secret_provider,
                name=credential.secret_name,
                version=credential.secret_version,
            ),
            principal_fingerprint=credential.principal_fingerprint,
            principal_label=credential.external_principal_label,
        )


async def _create_connection(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    source: _SourceKey,
    reference: SecretReference,
    service_account_email: str | None,
    requires_discovery: bool,
) -> IntegrationConnection:
    credential = await store_secret_reference_credential(
        db,
        provider_key=source.provider_key,
        auth_mode=source.auth_mode,
        secret_reference=reference,
        external_principal_label=service_account_email or source.principal_label,
        principal_fingerprint=source.principal_fingerprint,
        owner_workspace_id=workspace.id,
    )
    discover = requires_discovery or source.auth_mode == "service_account"
    connection = IntegrationConnection(
        provider_key=source.provider_key,
        label=source.label,
        owner_workspace_id=workspace.id,
        credential_id=credential.id,
        connected_by_user_id=actor.id,
        status=CONNECTION_STATUS_DISCOVERY_PENDING if discover else CONNECTION_STATUS_ACTIVE,
        provider_metadata=(
            {"service_account_email": service_account_email} if service_account_email else {}
        ),
    )
    db.add(connection)
    await db.flush()
    if discover:
        await enqueue_discovery(db, connection=connection)
    return connection


async def _record_reuse_audits(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    source: _SourceKey,
    connection: IntegrationConnection,
    connection_reference: SecretReference,
) -> None:
    await safe_record_operation_audit_event(
        db,
        workspace_id=workspace.id,
        action=AuditAction.CREATE,
        resource_type=AuditResourceType.INTEGRATION_CONNECTION,
        resource_id=connection.id,
        actor_type=AuditActorType.USER,
        actor_id=actor.id,
        requested_by_user_id=actor.id,
        details={
            "provider_key": source.provider_key,
            "auth_mode": source.auth_mode,
            "reference": connection_reference.render(),
            "reused_from_connection_id": str(source.connection_id),
            "reused_from_workspace_id": str(source.workspace_id),
        },
    )
    async with tenant_context(db, workspace_id=source.workspace_id, user_id=actor.id):
        await safe_record_operation_audit_event(
            db,
            workspace_id=source.workspace_id,
            action=AuditAction.READ,
            resource_type=AuditResourceType.INTEGRATION_CONNECTION,
            resource_id=source.connection_id,
            actor_type=AuditActorType.USER,
            actor_id=actor.id,
            requested_by_user_id=actor.id,
            details={
                "provider_key": source.provider_key,
                "key_copied_to_workspace_id": str(workspace.id),
            },
        )


def _not_found() -> IntegrationNotFoundError:
    return IntegrationNotFoundError(
        "Integration connection not found",
        operation="reuse_connection_key",
    )
