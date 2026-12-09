# apps/api/services/integrations/connections/replace_credential.py

"""Replace a non-OAuth credential without replacing its connection."""

import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import tenant_context
from core.exceptions.integration import (
    IntegrationConnectionError,
    IntegrationValidationError,
)
from models.integrations import ExternalCredential, IntegrationConnection
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.audit_events import (
    AuditAction,
    AuditActorType,
    AuditResourceType,
    safe_record_operation_audit_event,
)
from services.integrations.connections.schemas import (
    ConnectionCopyRead,
    CredentialReplacementRead,
    CredentialReplacementRequest,
)
from services.integrations.connections.utils import (
    ConnectionCopy,
    connection_to_read,
    find_connection_copies,
    get_visible_connection,
    require_connection_mutation_allowed,
)
from services.integrations.credentials import parse_google_service_account_json
from services.integrations.credentials.utils import release_stored_secret
from services.integrations.discovery import enqueue_discovery
from services.integrations.manifest import PROVIDER_MANIFESTS
from services.integrations.utils import (
    compute_principal_fingerprint,
    ensure_credential_keys_loaded,
    record_integration_audit,
)
from services.secrets import resolve_secret, write_secret
from services.secrets.domain import SecretReference
from services.secrets.factory import get_secrets_provider

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Replacement:
    """What every copy takes from the replaced credential."""

    connection_id: UUID
    auth_mode: str
    value: str
    previous_fingerprint: str
    principal_fingerprint: str
    principal_label: str | None


async def replace_credential(
    db: AsyncSession,
    *,
    connection_id: UUID,
    actor: User,
    workspace: Workspace,
    membership: WorkspaceMembership,
    payload: CredentialReplacementRequest,
) -> CredentialReplacementRead:
    visible = await get_visible_connection(
        db,
        connection_id=connection_id,
        actor=actor,
        workspace=workspace,
    )
    require_connection_mutation_allowed(visible, actor=actor, membership=membership)
    current_credential = await db.get(ExternalCredential, visible.credential_id)
    _validate_replaceable(visible, current_credential)
    if current_credential is None:  # narrowed by _validate_replaceable
        raise AssertionError("Credential validation must reject missing credentials")
    # Found before the replacement changes the fingerprint the copies share.
    copies: list[ConnectionCopy] = []
    if payload.update_copies and visible.owner_workspace_id is not None:
        copies = await find_connection_copies(
            actor_id=actor.id, workspace_id=workspace.id, credential=current_credential
        )
    previous_fingerprint = current_credential.principal_fingerprint
    owner_user_id = visible.owner_user_id
    if owner_user_id is not None and payload.secret_reference is not None:
        raise IntegrationValidationError(
            "Personal connections need the credential itself, not a secret reference",
            provider_key=visible.provider_key,
            operation="replace_credential",
        )
    manifest = PROVIDER_MANIFESTS.get(visible.provider_key)
    keeps_account = manifest is not None and "account" in manifest.required_form_fields

    created_reference = False
    replacement_reference: SecretReference
    service_account_email: str | None = None
    principal_id: str
    principal_label: str | None = None
    try:
        if payload.secret_reference is not None:
            replacement_reference = SecretReference(
                provider=payload.secret_reference.provider,
                name=payload.secret_reference.name,
                version=payload.secret_reference.version,
            )
            raw_value = await resolve_secret(
                db,
                replacement_reference,
                workspace_id=workspace.id,
                actor_id=actor.id,
            )
            if current_credential.auth_mode == "service_account":
                parsed = parse_google_service_account_json(
                    raw_value,
                    provider_key=visible.provider_key,
                )
                service_account_email = parsed.client_email
        else:
            raw_value = _raw_replacement_value(current_credential.auth_mode, payload)
            if current_credential.auth_mode == "service_account":
                parsed = parse_google_service_account_json(
                    raw_value,
                    provider_key=visible.provider_key,
                )
                service_account_email = parsed.client_email
            replacement_reference = await write_secret(
                db,
                name=current_credential.secret_name or "",
                value=raw_value,
                workspace_id=workspace.id,
                owner_user_id=owner_user_id,
                actor_id=actor.id,
            )
            created_reference = True

        if current_credential.auth_mode == "service_account":
            if service_account_email is None:
                raise AssertionError("Service-account validation must produce an email")
            principal_id = service_account_email
            principal_label = service_account_email
        else:
            principal_id = replacement_reference.name

        connection, credential = await _lock_current_rows(
            db,
            connection_id=visible.id,
            expected_credential_id=current_credential.id,
            expected_auth_mode=current_credential.auth_mode,
        )
        await ensure_credential_keys_loaded(db)
        previous_reference = _stored_reference(credential)
        # A new password for the same account keeps the account's identity.
        _point_at_replacement(
            connection,
            credential,
            reference=replacement_reference,
            principal_fingerprint=(
                credential.principal_fingerprint
                if keeps_account
                else compute_principal_fingerprint(connection.provider_key, principal_id)
            ),
            principal_label=credential.external_principal_label
            if keeps_account
            else principal_label,
        )
        await record_integration_audit(
            db,
            workspace_id=workspace.id,
            action=AuditAction.UPDATE,
            resource_type=AuditResourceType.INTEGRATION_CREDENTIAL,
            resource_id=credential.id,
            details={
                "provider_key": connection.provider_key,
                "auth_mode": credential.auth_mode,
                "reference": replacement_reference.render(),
                "principal_fingerprint": credential.principal_fingerprint,
            },
        )
        await enqueue_discovery(db, connection=connection)
        await db.flush()
    except Exception:
        if created_reference:
            await _discard_version(replacement_reference)
        raise
    if previous_reference != replacement_reference:
        await release_stored_secret(
            db,
            credential_id=credential.id,
            ref=previous_reference,
            workspace_id=workspace.id,
            version_only=True,
            owner_user_id=owner_user_id,
            actor_id=actor.id,
        )
    updated, not_updated = await _replace_copies(
        db,
        copies=copies,
        replacement=_Replacement(
            connection_id=connection.id,
            auth_mode=credential.auth_mode,
            value=raw_value,
            previous_fingerprint=previous_fingerprint,
            principal_fingerprint=credential.principal_fingerprint,
            principal_label=credential.external_principal_label,
        ),
        actor=actor,
    )
    read = await connection_to_read(db, connection, include_credential=True)
    return CredentialReplacementRead(
        **read.model_dump(), copies_updated=updated, copies_not_updated=not_updated
    )


async def _replace_copies(
    db: AsyncSession,
    *,
    copies: list[ConnectionCopy],
    replacement: _Replacement,
    actor: User,
) -> tuple[list[ConnectionCopyRead], list[ConnectionCopyRead]]:
    """Replace each copy on its own; a workspace with any failed copy is not updated."""
    names: dict[UUID, str] = {}
    failed: set[UUID] = set()
    for copy in copies:
        names[copy.workspace_id] = copy.workspace_name
        if not await _replace_copy(db, copy=copy, replacement=replacement, actor=actor):
            failed.add(copy.workspace_id)
    ordered = [
        ConnectionCopyRead(workspace_id=workspace_id, workspace_name=name)
        for workspace_id, name in sorted(names.items(), key=lambda item: item[1].lower())
    ]
    return (
        [copy for copy in ordered if copy.workspace_id not in failed],
        [copy for copy in ordered if copy.workspace_id in failed],
    )


async def _replace_copy(
    db: AsyncSession,
    *,
    copy: ConnectionCopy,
    replacement: _Replacement,
    actor: User,
) -> bool:
    # The savepoint wraps the tenant switch so a failure rolls both back together.
    written: SecretReference | None = None
    try:
        async with (
            db.begin_nested(),
            tenant_context(db, workspace_id=copy.workspace_id, user_id=actor.id),
        ):
            connection, credential = await _lock_current_rows(
                db,
                connection_id=copy.connection_id,
                expected_credential_id=copy.credential_id,
                expected_auth_mode=replacement.auth_mode,
            )
            if credential.principal_fingerprint != replacement.previous_fingerprint:
                raise IntegrationConnectionError(
                    "Copy changed while the replacement was being prepared",
                    connection_id=str(copy.connection_id),
                    operation="replace_credential",
                )
            previous = _stored_reference(credential)
            written = await write_secret(
                db,
                name=credential.secret_name or "",
                value=replacement.value,
                workspace_id=copy.workspace_id,
                actor_id=actor.id,
            )
            _point_at_replacement(
                connection,
                credential,
                reference=written,
                principal_fingerprint=replacement.principal_fingerprint,
                principal_label=replacement.principal_label,
            )
            await safe_record_operation_audit_event(
                db,
                workspace_id=copy.workspace_id,
                action=AuditAction.UPDATE,
                resource_type=AuditResourceType.INTEGRATION_CREDENTIAL,
                resource_id=credential.id,
                actor_type=AuditActorType.USER,
                actor_id=actor.id,
                requested_by_user_id=actor.id,
                details={
                    "provider_key": connection.provider_key,
                    "auth_mode": credential.auth_mode,
                    "reference": written.render(),
                    "principal_fingerprint": credential.principal_fingerprint,
                    "replaced_with_connection_id": str(replacement.connection_id),
                },
            )
            await enqueue_discovery(db, connection=connection)
            await db.flush()
    except Exception:
        logger.warning("Failed to replace a copy of an integration key", exc_info=True)
        if written is not None:
            await _discard_version(written)
        return False
    async with tenant_context(db, workspace_id=copy.workspace_id, user_id=actor.id):
        await release_stored_secret(
            db,
            credential_id=copy.credential_id,
            ref=previous,
            workspace_id=copy.workspace_id,
            version_only=True,
            actor_id=actor.id,
        )
    return True


def _stored_reference(credential: ExternalCredential) -> SecretReference:
    return SecretReference(
        provider=credential.secret_provider,
        name=credential.secret_name,
        version=credential.secret_version,
    )


def _point_at_replacement(
    connection: IntegrationConnection,
    credential: ExternalCredential,
    *,
    reference: SecretReference,
    principal_fingerprint: str,
    principal_label: str | None,
) -> None:
    credential.secret_provider = reference.provider
    credential.secret_name = reference.name
    credential.secret_version = reference.version
    credential.principal_fingerprint = principal_fingerprint
    credential.external_principal_label = principal_label
    if credential.auth_mode == "service_account":
        connection.provider_metadata = {
            **(connection.provider_metadata or {}),
            "service_account_email": principal_label,
        }


async def _discard_version(reference: SecretReference) -> None:
    try:
        await get_secrets_provider().destroy_secret_version(reference)
    except Exception:
        logger.warning("Failed to clean up an unreferenced credential version", exc_info=True)


def _validate_replaceable(
    connection: IntegrationConnection,
    credential: ExternalCredential | None,
) -> None:
    if connection.status == "revoked":
        raise IntegrationConnectionError(
            "Revoked connections cannot replace credentials",
            provider_key=connection.provider_key,
            connection_id=str(connection.id),
            operation="replace_credential",
        )
    if credential is None or credential.deleted or credential.revoked_at is not None:
        raise IntegrationConnectionError(
            "Connection credential is missing or revoked",
            provider_key=connection.provider_key,
            connection_id=str(connection.id),
            operation="replace_credential",
        )
    if credential.auth_mode == "oauth":
        raise IntegrationValidationError(
            "OAuth connections must use the sign-in flow",
            provider_key=connection.provider_key,
            connection_id=str(connection.id),
            operation="replace_credential",
        )
    if credential.auth_mode == "system_token":
        raise IntegrationValidationError(
            "System-token credentials cannot be replaced by users",
            provider_key=connection.provider_key,
            connection_id=str(connection.id),
            operation="replace_credential",
        )


def _raw_replacement_value(
    auth_mode: str,
    payload: CredentialReplacementRequest,
) -> str:
    if auth_mode == "api_key" and payload.api_key is not None:
        return payload.api_key.get_secret_value()
    if auth_mode == "service_account" and payload.service_account_json is not None:
        return payload.service_account_json.get_secret_value()
    expected = "api_key" if auth_mode == "api_key" else "service_account_json"
    raise IntegrationValidationError(
        f"Credential replacement for this connection requires {expected}",
        operation="replace_credential",
    )


async def _lock_current_rows(
    db: AsyncSession,
    *,
    connection_id: UUID,
    expected_credential_id: UUID,
    expected_auth_mode: str,
) -> tuple[IntegrationConnection, ExternalCredential]:
    connection = await db.scalar(
        select(IntegrationConnection)
        .where(
            IntegrationConnection.id == connection_id,
            IntegrationConnection.credential_id == expected_credential_id,
            IntegrationConnection.deleted.is_(False),
        )
        .with_for_update()
    )
    credential = await db.scalar(
        select(ExternalCredential)
        .where(
            ExternalCredential.id == expected_credential_id,
            ExternalCredential.auth_mode == expected_auth_mode,
            ExternalCredential.deleted.is_(False),
            ExternalCredential.revoked_at.is_(None),
        )
        .with_for_update()
    )
    if connection is None or credential is None:
        raise IntegrationConnectionError(
            "Connection changed while its credential was being prepared",
            connection_id=str(connection_id),
            operation="replace_credential",
        )
    _validate_replaceable(connection, credential)
    return connection, credential
