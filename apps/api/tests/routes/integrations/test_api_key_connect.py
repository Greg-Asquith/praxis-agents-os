# apps/api/tests/routes/integrations/test_api_key_connect.py

"""Security and RBAC tests for API-key connection intake."""

import json
from importlib import import_module
from types import SimpleNamespace
from uuid import uuid4

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import set_session_tenant_context
from core.exceptions.integration import (
    IntegrationCredentialUnavailableError,
    IntegrationNotFoundError,
    IntegrationValidationError,
)
from models.audit_event import AuditEvent
from models.integrations import ExternalCredential, IntegrationConnection
from models.jobs import Job
from models.workspace import WorkspaceRole
from services.integrations.connections.schemas import ApiKeyConnectRequest
from services.integrations.credentials import get_usable_connection_credential
from services.integrations.manifest import PROVIDER_MANIFESTS, IntegrationProviderManifest
from services.secrets import resolve_secret
from services.secrets.domain import SecretReference
from tests.routes.integrations.conftest import create_identity

pytestmark = pytest.mark.asyncio


async def test_new_secret_is_deleted_when_connection_persistence_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = import_module("services.integrations.connections.connect_api_key")
    reference = SecretReference(provider="local", name="temporary-secret", version="1")
    deleted: list[SecretReference] = []

    async def write_secret(*args, **kwargs):
        return reference

    async def fail_store(*args, **kwargs):
        raise RuntimeError("database write failed")

    async def delete_secret(db, ref, **kwargs):
        deleted.append(ref)
        return True

    monkeypatch.setattr(module, "write_secret", write_secret)
    monkeypatch.setattr(module, "store_secret_reference_credential", fail_store)
    monkeypatch.setattr(module, "delete_secret", delete_secret)

    with pytest.raises(RuntimeError, match="database write failed"):
        await module.connect_api_key(
            object(),
            actor=SimpleNamespace(id=uuid4()),
            workspace=SimpleNamespace(id=uuid4()),
            membership=SimpleNamespace(role=WorkspaceRole.OWNER.value),
            payload=ApiKeyConnectRequest(
                provider_key="airtable",
                label="Compensated",
                api_key="secret-value",
            ),
        )

    assert deleted == [reference]


@pytest.mark.parametrize("provider_key", ["airtable"])
async def test_raw_api_key_is_replaced_by_reference_everywhere(
    provider_key: str,
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
    caplog: pytest.LogCaptureFixture,
) -> None:
    raw_key = "pat-never-persist-this-value"
    response = await db_async_client.post(
        "/api/v1/integrations/connections/api-key",
        headers=integration_identity["headers"],
        json={"provider_key": provider_key, "label": "Production", "api_key": raw_key},
    )
    assert response.status_code == 200, response.text
    assert raw_key not in response.text
    assert response.json()["credential"]["secret_reference"].startswith(
        f"local:workspaces/{integration_identity['workspace'].id}/"
    )

    connection = await db_session.get(IntegrationConnection, response.json()["id"])
    assert connection is not None and connection.status == "discovery_pending"
    credential = await db_session.get(ExternalCredential, connection.credential_id)
    assert credential is not None
    assert credential.auth_mode == "api_key"
    assert credential.access_token_encrypted is None
    assert credential.refresh_token_encrypted is None
    assert credential.secret_provider == "local"
    assert credential.secret_name in response.json()["credential"]["secret_reference"]
    discovery_job = await db_session.scalar(
        select(Job).where(
            Job.kind == "integrations.discover_resources",
            Job.subject_id == connection.id,
        )
    )
    assert discovery_job is not None and discovery_job.payload == {}
    serialized_audits = json.dumps(
        [event.details for event in (await db_session.scalars(select(AuditEvent))).all()]
    )
    assert raw_key not in serialized_audits
    assert raw_key not in caplog.text


async def test_member_cannot_enter_api_key(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
) -> None:
    workspace = integration_identity["workspace"]
    _user, _workspace, _membership, headers = await create_identity(
        db_session,
        role=WorkspaceRole.MEMBER,
        workspace=workspace,
    )
    response = await db_async_client.post(
        "/api/v1/integrations/connections/api-key",
        headers=headers,
        json={"provider_key": "airtable", "label": "Denied", "api_key": "secret"},
    )
    assert response.status_code == 403
    assert response.headers["content-type"].startswith("application/problem+json")


async def test_reference_only_connect_rejects_another_workspaces_secret(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
) -> None:
    initial = await db_async_client.post(
        "/api/v1/integrations/connections/api-key",
        headers=integration_identity["headers"],
        json={"provider_key": "airtable", "label": "First workspace", "api_key": "foreign"},
    )
    assert initial.status_code == 200
    connection = await db_session.get(IntegrationConnection, initial.json()["id"])
    credential = await db_session.get(ExternalCredential, connection.credential_id)

    _user, _workspace, _membership, other_headers = await create_identity(
        db_session,
        role=WorkspaceRole.OWNER,
    )
    response = await db_async_client.post(
        "/api/v1/integrations/connections/api-key",
        headers=other_headers,
        json={
            "provider_key": "airtable",
            "label": "Cross-workspace reference",
            "secret_reference": {
                "provider": credential.secret_provider,
                "name": credential.secret_name,
                "version": credential.secret_version,
            },
        },
    )

    assert response.status_code == 400
    assert "not authorized for this workspace" in response.text


PERSONAL_PROVIDER = "personal_mail"
PERSONAL_CONNECT_URL = "/api/v1/integrations/connections/api-key"


@pytest.fixture
def personal_provider() -> None:
    PROVIDER_MANIFESTS[PERSONAL_PROVIDER] = IntegrationProviderManifest(
        provider_key=PERSONAL_PROVIDER,
        display_name="Personal Mail",
        auth_modes=("api_key",),
        owner_scope="user",
        required_form_fields=("account", "app_password"),
    )


def _stored_reference(credential: ExternalCredential) -> SecretReference:
    return SecretReference(
        provider=credential.secret_provider,
        name=credential.secret_name,
        version=credential.secret_version,
    )


async def test_personal_connection_is_refused_to_an_admin_in_the_same_workspace(
    personal_provider: None,
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
) -> None:
    workspace = integration_identity["workspace"]
    member, _workspace, _membership, member_headers = await create_identity(
        db_session, role=WorkspaceRole.MEMBER, workspace=workspace
    )
    admin, _workspace, _membership, admin_headers = await create_identity(
        db_session, role=WorkspaceRole.ADMIN, workspace=workspace
    )
    for account in (None, "person@example.com\r\nA1 LOGOUT"):
        refused = await db_async_client.post(
            PERSONAL_CONNECT_URL,
            headers=member_headers,
            json={
                "provider_key": PERSONAL_PROVIDER,
                "label": "Mail",
                "account": account,
                "api_key": "app-password",
            },
        )
        assert refused.status_code == 400

    connected = await db_async_client.post(
        PERSONAL_CONNECT_URL,
        headers=member_headers,
        json={
            "provider_key": PERSONAL_PROVIDER,
            "label": "Mail",
            "account": " Person@Example.com ",
            "api_key": "app-password",
        },
    )

    assert connected.status_code == 200, connected.text
    body = connected.json()
    assert body["owner_scope"] == "user"
    assert body["owner_user_id"] == str(member.id)
    assert body["credential"]["external_principal_label"] == "Person@Example.com"
    assert body["credential"]["secret_reference"].startswith(f"local:users/{member.id}/")
    connection_url = f"/api/v1/integrations/connections/{body['id']}"
    for response in (
        await db_async_client.get(connection_url, headers=admin_headers),
        await db_async_client.put(
            f"{connection_url}/credential", headers=admin_headers, json={"api_key": "taken"}
        ),
        await db_async_client.post(f"{connection_url}/revoke", headers=admin_headers),
    ):
        assert response.status_code == 404, response.text

    await set_session_tenant_context(db_session, workspace_id=workspace.id, user_id=member.id)
    connection = await db_session.get(IntegrationConnection, body["id"])
    credential = await db_session.get(ExternalCredential, connection.credential_id)
    reference = _stored_reference(credential)
    with pytest.raises(IntegrationNotFoundError):
        await get_usable_connection_credential(
            db_session, connection_id=connection.id, actor=admin, workspace=workspace
        )
    with pytest.raises(IntegrationValidationError, match="another person"):
        await resolve_secret(db_session, reference, workspace_id=workspace.id, actor_id=admin.id)
    assert (
        await resolve_secret(db_session, reference, workspace_id=workspace.id, actor_id=member.id)
        == "app-password"
    )


async def test_personal_connection_finds_duplicates_and_keeps_its_account_on_replacement(
    personal_provider: None,
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
) -> None:
    headers = integration_identity["headers"]
    user = integration_identity["user"]
    first = await db_async_client.post(
        PERSONAL_CONNECT_URL,
        headers=headers,
        json={
            "provider_key": PERSONAL_PROVIDER,
            "label": "Mail",
            "account": "person@example.com",
            "api_key": "first-password",
        },
    )
    second = await db_async_client.post(
        PERSONAL_CONNECT_URL,
        headers=headers,
        json={
            "provider_key": PERSONAL_PROVIDER,
            "label": "Mail again",
            "account": "PERSON@example.com",
            "api_key": "second-password",
        },
    )
    assert first.status_code == 200 and second.status_code == 200, second.text
    assert second.json()["duplicate_of_connection_ids"] == [first.json()["id"]]
    fingerprint = first.json()["credential"]["principal_fingerprint"]

    replaced = await db_async_client.put(
        f"/api/v1/integrations/connections/{first.json()['id']}/credential",
        headers=headers,
        json={"api_key": "replacement-password"},
    )

    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["credential"]["principal_fingerprint"] == fingerprint
    assert replaced.json()["credential"]["external_principal_label"] == "person@example.com"
    await set_session_tenant_context(
        db_session, workspace_id=integration_identity["workspace"].id, user_id=user.id
    )
    connection = await db_session.get(IntegrationConnection, first.json()["id"])
    credential = await db_session.get(ExternalCredential, connection.credential_id)
    reference = _stored_reference(credential)
    assert reference.name.startswith(f"users/{user.id}/")
    assert await resolve_secret(db_session, reference) == "replacement-password"

    revoked = await db_async_client.post(
        f"/api/v1/integrations/connections/{first.json()['id']}/revoke", headers=headers
    )

    assert revoked.status_code == 200, revoked.text
    with pytest.raises(IntegrationCredentialUnavailableError):
        await resolve_secret(db_session, reference)
