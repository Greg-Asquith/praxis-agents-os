# apps/api/tests/routes/integrations/test_connection_lifecycle_routes.py

"""Connection read, rename, reconnect, revoke, and stored-key removal lifecycle tests."""

from dataclasses import replace
from datetime import UTC, datetime
from importlib import import_module

import pytest
from cryptography.fernet import Fernet
from httpx2 import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import set_session_tenant_context
from core.exceptions.integration import IntegrationAuthError, IntegrationCredentialUnavailableError
from integrations.gmail import PROVIDER as GMAIL_PROVIDER
from models.audit_event import AuditEvent
from models.integrations import ExternalCredential, IntegrationConnection, IntegrationResource
from models.workspace import WorkspaceRole
from services.integrations.connections.complete_oauth_callback import DIFFERENT_ACCOUNT_MESSAGE
from services.integrations.credentials import (
    revoke_credential,
    store_oauth_credential,
    store_secret_reference_credential,
)
from services.integrations.oauth import ExternalPrincipal
from services.integrations.plugin import PROVIDER_PLUGINS, OAuthProtocol
from services.secrets import resolve_secret
from services.secrets.domain import SecretReference, workspace_secret_name
from services.secrets.factory import get_secrets_provider
from tests.routes.integrations.conftest import create_identity

pytestmark = pytest.mark.asyncio


async def _oauth_connection(db: AsyncSession, identity: dict[str, object]) -> IntegrationConnection:
    credential = await store_oauth_credential(
        db,
        provider_key="gmail",
        token_payload={
            "access_token": "access-value",
            "refresh_token": "refresh-value",
            "expires_in": 3600,
        },
        external_principal_id="principal-lifecycle",
        external_principal_label="owner@example.com",
        granted_scopes=["scope-a"],
    )
    connection = IntegrationConnection(
        provider_key="gmail",
        label="Before",
        owner_user_id=identity["user"].id,
        credential_id=credential.id,
        connected_by_user_id=identity["user"].id,
        status="active",
    )
    db.add(connection)
    await db.commit()
    return connection


async def test_rename_and_revoke_crypto_shreds_even_when_remote_fails(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = await _oauth_connection(db_session, integration_identity)
    connection_id = connection.id
    rename = await db_async_client.patch(
        f"/api/v1/integrations/connections/{connection_id}",
        headers=integration_identity["headers"],
        json={"label": "After"},
    )
    assert rename.status_code == 200
    assert rename.json()["label"] == "After"

    module = import_module("services.integrations.connections.revoke_connection")
    revoking_config = replace(
        GMAIL_PROVIDER.oauth_config(),
        revoke_url="https://provider.example.test/revoke",
        protocol=OAuthProtocol(),
    )
    monkeypatch.setitem(
        PROVIDER_PLUGINS, "gmail", replace(GMAIL_PROVIDER, oauth_config=lambda: revoking_config)
    )

    async def failed_revoke(**kwargs):
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(module, "revoke_authorization_token", failed_revoke)
    revoke = await db_async_client.post(
        f"/api/v1/integrations/connections/{connection_id}/revoke",
        headers=integration_identity["headers"],
    )
    assert revoke.status_code == 200, revoke.text
    assert revoke.json()["status"] == "revoked"
    db_session.expire_all()
    persisted = await db_session.get(IntegrationConnection, connection_id)
    credential = await db_session.get(ExternalCredential, persisted.credential_id)
    assert credential.access_token_encrypted is None
    assert credential.refresh_token_encrypted is None
    assert credential.revoked_at is not None

    rejected = await db_async_client.post(
        f"/api/v1/integrations/connections/{connection_id}/test",
        headers=integration_identity["headers"],
    )
    assert rejected.status_code == 400

    path = f"/api/v1/integrations/connections/{connection_id}"
    removed = await db_async_client.delete(path, headers=integration_identity["headers"])
    assert removed.status_code == 204
    assert (
        await db_async_client.get(path, headers=integration_identity["headers"])
    ).status_code == 404


async def test_google_disconnect_destroys_tokens_without_calling_google(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = await _oauth_connection(db_session, integration_identity)
    connection_id = connection.id
    module = import_module("services.integrations.oauth.exchange_authorization_code")
    requests: list[str] = []

    async def request_with_retries(_method: str, url: str, **_kwargs):
        requests.append(url)

    monkeypatch.setattr(module, "request_with_retries", request_with_retries)
    revoke = await db_async_client.post(
        f"/api/v1/integrations/connections/{connection_id}/revoke",
        headers=integration_identity["headers"],
    )

    assert revoke.status_code == 200, revoke.text
    assert requests == []
    db_session.expire_all()
    persisted = await db_session.get(IntegrationConnection, connection_id)
    credential = await db_session.get(ExternalCredential, persisted.credential_id)
    assert persisted.status == "revoked"
    assert credential.access_token_encrypted is None
    assert credential.refresh_token_encrypted is None


async def test_remove_requires_disconnect_and_retains_the_disconnect_audit(
    db_session: AsyncSession, db_async_client: AsyncClient, integration_identity: dict[str, object]
) -> None:
    *_, member_headers = await create_identity(
        db_session, role=WorkspaceRole.MEMBER, workspace=integration_identity["workspace"]
    )
    headers = integration_identity["headers"]
    created = await db_async_client.post(
        "/api/v1/integrations/connections/api-key",
        headers=headers,
        json={"provider_key": "airtable", "label": "Client", "api_key": "client-key"},
    )
    connection_id = created.json()["id"]
    path = f"/api/v1/integrations/connections/{connection_id}"
    assert (await db_async_client.delete(path, headers=headers)).status_code == 400
    assert (await db_async_client.post(f"{path}/revoke", headers=headers)).status_code == 200
    assert (await db_async_client.delete(path, headers=member_headers)).status_code == 403
    assert (await db_async_client.delete(path, headers=headers)).status_code == 204
    listed = await db_async_client.get("/api/v1/integrations/connections", headers=headers)
    assert listed.json()["total"] == 0
    assert await db_session.scalar(
        select(AuditEvent.id).where(
            AuditEvent.resource_id == connection_id,
            AuditEvent.details["to"].astext == "revoked",
        )
    )


async def test_read_only_connection_list_omits_credential_values(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
) -> None:
    await _oauth_connection(db_session, integration_identity)
    response = await db_async_client.get(
        "/api/v1/integrations/connections",
        headers=integration_identity["headers"],
    )
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["limit"] == 50
    assert response.json()["offset"] == 0
    body = response.text
    assert "access-value" not in body
    assert "refresh-value" not in body

    # The durable independent-session transition is asserted with real
    # committed connections in test_refresh_locking.


async def test_refresh_auth_failure_and_guarded_reauth_uses_one_connection_audit(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = await _oauth_connection(db_session, integration_identity)
    connection_id = connection.id
    old_credential_id = connection.credential_id
    refresh_utils_module = import_module("services.integrations.connections.utils")

    async def rejected_refresh(*, provider_key: str, refresh_token: str):
        raise IntegrationAuthError(
            "Refresh rejected",
            provider_key=provider_key,
            operation="oauth_token_refresh",
        )

    monkeypatch.setattr(refresh_utils_module, "refresh_authorization_token", rejected_refresh)
    failed = await db_async_client.post(
        f"/api/v1/integrations/connections/{connection_id}/refresh",
        headers=integration_identity["headers"],
    )
    assert failed.status_code == 401
    db_session.expire_all()
    persisted = await db_session.get(IntegrationConnection, connection_id)
    assert persisted is not None
    # Durable refresh-failure transitions are covered with independent
    # committed sessions in test_refresh_locking. The route fixture rolls its
    # outer transaction back on the intentional 401, so seed the reauth state
    # explicitly for the route-level restart assertion.
    persisted.status = "needs_reauth"
    persisted.status_reason = "credential_refresh_failed"
    await db_session.commit()

    before = await db_session.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.resource_type == "integration_connection",
            AuditEvent.resource_id == str(connection_id),
        )
    )
    restarted = await db_async_client.post(
        "/api/v1/integrations/connections/oauth/start",
        headers=integration_identity["headers"],
        json={
            "provider_key": "gmail",
            "owner_scope": "user",
            "label": "Reauthorized inbox",
            "connection_id": str(connection_id),
        },
    )
    assert restarted.status_code == 200, restarted.text
    after = await db_session.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.resource_type == "integration_connection",
            AuditEvent.resource_id == str(connection_id),
        )
    )
    assert after == before + 1
    db_session.expire_all()
    persisted = await db_session.get(IntegrationConnection, connection_id)
    assert persisted is not None and persisted.status == "auth_pending"
    assert persisted.credential_id == old_credential_id

    cancelled = await db_async_client.post(
        "/api/v1/integrations/oauth/callback",
        headers=integration_identity["headers"],
        json={"state": restarted.json()["state"], "error": "access_denied"},
    )
    assert cancelled.status_code == 401
    db_session.expire_all()
    persisted = await db_session.get(IntegrationConnection, connection_id)
    previous_credential = await db_session.get(ExternalCredential, old_credential_id)
    assert persisted is not None and persisted.status == "needs_reauth"
    assert persisted.credential_id == old_credential_id
    assert previous_credential is not None
    assert previous_credential.access_token == "access-value"


async def _start_reconnect(
    client: AsyncClient, identity: dict[str, object], connection_id: object
) -> str:
    started = await client.post(
        "/api/v1/integrations/connections/oauth/start",
        headers=identity["headers"],
        json={
            "provider_key": "gmail",
            "owner_scope": "user",
            "label": "Ignored on reconnect",
            "connection_id": str(connection_id),
        },
    )
    assert started.status_code == 200, started.text
    return started.json()["state"]


def _patch_google_sign_in(
    monkeypatch: pytest.MonkeyPatch,
    *,
    principal_id: str = "principal-lifecycle",
    on_exchange=None,
) -> None:
    module = import_module("services.integrations.connections.complete_oauth_callback")

    async def exchange(**_kwargs):
        if on_exchange is not None:
            await on_exchange()
        return {
            "access_token": "new-access",
            "refresh_token": "new-refresh",
            "expires_in": 3600,
            "scope": "https://www.googleapis.com/auth/gmail.readonly",
        }

    async def principal(**_kwargs):
        return ExternalPrincipal(principal_id, "owner@example.com")

    monkeypatch.setattr(module, "exchange_authorization_code", exchange)
    monkeypatch.setattr(module, "resolve_external_principal", principal)


async def _callback(client: AsyncClient, identity: dict[str, object], state: str, **body: str):
    return await client.post(
        "/api/v1/integrations/oauth/callback",
        headers=identity["headers"],
        json={"state": state, **body},
    )


async def test_cancelled_reconnect_leaves_a_working_connection_untouched(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
) -> None:
    connection = await _oauth_connection(db_session, integration_identity)
    connection_id, credential_id = connection.id, connection.credential_id

    state = await _start_reconnect(db_async_client, integration_identity, connection_id)
    db_session.expire_all()
    started = await db_session.get(IntegrationConnection, connection_id)
    assert (started.status, started.label) == ("active", "Before")

    cancelled = await _callback(db_async_client, integration_identity, state, error="access_denied")

    assert cancelled.status_code == 401
    db_session.expire_all()
    persisted = await db_session.get(IntegrationConnection, connection_id)
    credential = await db_session.get(ExternalCredential, credential_id)
    assert persisted.status == "active"
    assert persisted.credential_id == credential_id
    assert credential.access_token == "access-value"


async def test_reconnect_after_key_rotation_swaps_the_credential_and_keeps_resources(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = await _oauth_connection(db_session, integration_identity)
    connection_id, old_credential_id = connection.id, connection.credential_id
    now = datetime.now(UTC)
    resource = IntegrationResource(
        connection_id=connection_id,
        resource_type="gmail_mailbox",
        external_id="me",
        display_name="Inbox",
        enabled=True,
        first_seen_at=now,
        last_seen_at=now,
    )
    db_session.add(resource)
    await db_session.commit()
    resource_id = resource.id
    utils_module = import_module("services.integrations.utils")
    rotated = (Fernet.generate_key().decode(), *utils_module._root_key_strings)
    monkeypatch.setattr(utils_module, "_root_key_strings", rotated)
    _patch_google_sign_in(monkeypatch)

    state = await _start_reconnect(db_async_client, integration_identity, connection_id)
    completed = await _callback(db_async_client, integration_identity, state, code="code")

    assert completed.status_code == 200, completed.text
    db_session.expire_all()
    persisted = await db_session.get(IntegrationConnection, connection_id)
    old_credential = await db_session.get(ExternalCredential, old_credential_id)
    new_credential = await db_session.get(ExternalCredential, persisted.credential_id)
    kept = await db_session.get(IntegrationResource, resource_id)
    assert persisted.status == "discovery_pending"
    assert persisted.status_reason == "oauth_reconnected"
    assert new_credential.access_token == "new-access"
    assert old_credential.deleted and old_credential.access_token_encrypted is None
    assert kept is not None and kept.enabled


async def test_reconnect_with_a_different_account_is_refused(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = await _oauth_connection(db_session, integration_identity)
    connection_id, credential_id = connection.id, connection.credential_id
    _patch_google_sign_in(monkeypatch, principal_id="someone-else")

    state = await _start_reconnect(db_async_client, integration_identity, connection_id)
    refused = await _callback(db_async_client, integration_identity, state, code="code")

    assert refused.status_code == 401
    assert refused.json()["detail"] == DIFFERENT_ACCOUNT_MESSAGE
    db_session.expire_all()
    persisted = await db_session.get(IntegrationConnection, connection_id)
    assert persisted.status == "active"
    assert persisted.credential_id == credential_id
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(ExternalCredential)
            .where(ExternalCredential.access_token_encrypted.is_not(None))
        )
        == 1
    )


async def test_a_connection_disconnected_during_reconnect_stays_disconnected(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = await _oauth_connection(db_session, integration_identity)
    connection_id, credential_id = connection.id, connection.credential_id

    async def disconnect() -> None:
        row = await db_session.get(IntegrationConnection, connection_id)
        row.status = "revoked"
        await db_session.commit()

    _patch_google_sign_in(monkeypatch, on_exchange=disconnect)
    state = await _start_reconnect(db_async_client, integration_identity, connection_id)
    completed = await _callback(db_async_client, integration_identity, state, code="code")

    assert completed.status_code == 400
    db_session.expire_all()
    persisted = await db_session.get(IntegrationConnection, connection_id)
    assert persisted.status == "revoked"
    assert persisted.credential_id == credential_id


async def _pasted_key_credential(
    db: AsyncSession, identity: dict[str, object], *, secret_name: str
) -> tuple[ExternalCredential, SecretReference]:
    workspace = identity["workspace"]
    await set_session_tenant_context(db, workspace_id=workspace.id, user_id=identity["user"].id)
    reference = await get_secrets_provider().write_secret(secret_name, "pasted-key-value")
    credential = await store_secret_reference_credential(
        db,
        provider_key="airtable",
        auth_mode="api_key",
        secret_reference=reference,
        owner_workspace_id=workspace.id,
    )
    db.add(
        IntegrationConnection(
            provider_key="airtable",
            label="Pasted",
            owner_workspace_id=workspace.id,
            credential_id=credential.id,
            connected_by_user_id=identity["user"].id,
            status="active",
        )
    )
    await db.flush()
    return credential, reference


async def test_disconnect_leaves_a_key_outside_the_workspace_namespace(
    db_session: AsyncSession,
    integration_identity: dict[str, object],
) -> None:
    credential, reference = await _pasted_key_credential(
        db_session,
        integration_identity,
        secret_name="operator/airtable-key",  # noqa: S106 - inert reference name
    )

    await revoke_credential(db_session, credential_id=credential.id)

    assert credential.revoked_at is not None
    assert await resolve_secret(db_session, reference) == "pasted-key-value"


async def test_disconnect_completes_when_the_secrets_provider_refuses_the_delete(
    db_session: AsyncSession,
    integration_identity: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = integration_identity["workspace"]
    credential, _reference = await _pasted_key_credential(
        db_session,
        integration_identity,
        secret_name=workspace_secret_name(workspace.id, "integrations-airtable-refused"),
    )

    async def refuse(ref):
        raise IntegrationCredentialUnavailableError(
            "Secret could not be deleted", provider_key="local", operation="delete_secret"
        )

    monkeypatch.setattr(get_secrets_provider(), "delete_secret", refuse)
    await revoke_credential(db_session, credential_id=credential.id)

    connection = await db_session.scalar(
        select(IntegrationConnection).where(IntegrationConnection.credential_id == credential.id)
    )
    assert credential.revoked_at is not None
    assert connection.status == "revoked"


async def test_deleting_a_workspace_deletes_its_pasted_keys(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
) -> None:
    connected = await db_async_client.post(
        "/api/v1/integrations/connections/api-key",
        headers=integration_identity["headers"],
        json={"provider_key": "airtable", "label": "Client", "api_key": "client-key"},
    )
    assert connected.status_code == 200, connected.text
    connection = await db_session.get(IntegrationConnection, connected.json()["id"])
    credential = await db_session.get(ExternalCredential, connection.credential_id)
    reference = SecretReference(
        provider=credential.secret_provider,
        name=credential.secret_name,
        version=credential.secret_version,
    )

    deleted = await db_async_client.delete(
        f"/api/v1/workspaces/{integration_identity['workspace'].id}",
        headers=integration_identity["headers"],
    )

    assert deleted.status_code == 204, deleted.text
    with pytest.raises(IntegrationCredentialUnavailableError):
        await resolve_secret(db_session, reference)
