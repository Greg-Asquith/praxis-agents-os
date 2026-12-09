# apps/api/tests/routes/integrations/test_key_reuse.py

"""Reusing and replacing a pasted key across workspaces: authority, isolation, and redaction."""

import json
from datetime import UTC, datetime
from importlib import import_module
from types import SimpleNamespace
from uuid import uuid4

import pytest
from httpx2 import AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_maintenance_async_db_session_factory, set_session_tenant_context
from core.exceptions.integration import IntegrationCredentialUnavailableError
from models.audit_event import AuditEvent
from models.integrations import ExternalCredential, IntegrationConnection, IntegrationResource
from models.workspace import Workspace, WorkspaceMembership, WorkspaceRole
from services.integrations.credentials import store_oauth_credential
from services.secrets import resolve_secret
from services.secrets.domain import SecretReference, belongs_to_workspace
from tests.factories import build_workspace, build_workspace_membership
from tests.routes.integrations.conftest import create_identity

pytestmark = pytest.mark.asyncio

PRIVATE_KEY = "private-key-for-reuse-never-copy-in-clear"
SERVICE_ACCOUNT_JSON = json.dumps(
    {
        "type": "service_account",
        "project_id": "agency",
        "client_email": "agency@example.iam.gserviceaccount.com",
        "private_key": PRIVATE_KEY,
        "token_uri": "https://oauth2.googleapis.com/token",
    }
)


async def _add_workspace(
    db: AsyncSession, user_id, *, role: WorkspaceRole, name: str = "Client B"
) -> Workspace:
    workspace = build_workspace(slug=f"reuse-{uuid4().hex[:8]}", name=name)
    db.add(workspace)
    await db.flush()
    db.add(build_workspace_membership(workspace_id=workspace.id, user_id=user_id, role=role))
    await db.commit()
    return workspace


async def _connect_bigquery(client: AsyncClient, headers: dict[str, str]) -> str:
    response = await client.post(
        "/api/v1/integrations/connections/service-account",
        headers=headers,
        json={
            "provider_key": "bigquery",
            "label": "Agency Data",
            "service_account_json": SERVICE_ACCOUNT_JSON,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["id"]


async def _credential(db: AsyncSession, connection_id: str) -> ExternalCredential:
    connection = await db.get(IntegrationConnection, connection_id)
    credential = await db.get(ExternalCredential, connection.credential_id)
    assert credential is not None
    return credential


def _reference(credential: ExternalCredential) -> SecretReference:
    return SecretReference(
        provider=credential.secret_provider,
        name=credential.secret_name,
        version=credential.secret_version,
    )


async def test_owner_of_both_workspaces_reuses_a_key_with_nothing_switched_on(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
    caplog: pytest.LogCaptureFixture,
) -> None:
    user = integration_identity["user"]
    source_workspace = integration_identity["workspace"]
    source_id = await _connect_bigquery(db_async_client, integration_identity["headers"])
    db_session.add(
        IntegrationResource(
            connection_id=source_id,
            resource_type="project",
            external_id="client-a",
            display_name="Client A",
            enabled=True,
            first_seen_at=datetime.now(UTC),
            last_seen_at=datetime.now(UTC),
        )
    )
    await db_session.commit()
    target = await _add_workspace(db_session, user.id, role=WorkspaceRole.ADMIN)
    target_headers = {**integration_identity["headers"], "X-Workspace": target.slug}

    listed = await db_async_client.get(
        "/api/v1/integrations/connections/reusable-keys",
        headers=target_headers,
        params={"provider_key": "bigquery"},
    )
    assert listed.status_code == 200, listed.text
    assert listed.json() == [
        {
            "source_connection_id": source_id,
            "label": "Agency Data",
            "principal_label": "agency@example.iam.gserviceaccount.com",
            "workspace_name": source_workspace.name,
        }
    ]

    reused = await db_async_client.post(
        "/api/v1/integrations/connections/reuse-key",
        headers=target_headers,
        json={"source_connection_id": source_id},
    )

    assert reused.status_code == 200, reused.text
    assert PRIVATE_KEY not in reused.text
    copy_id = reused.json()["id"]
    await set_session_tenant_context(db_session, workspace_id=target.id, user_id=user.id)
    copy = await db_session.get(IntegrationConnection, copy_id)
    assert copy.owner_workspace_id == target.id
    assert copy.label == "Agency Data"
    assert copy.status == "discovery_pending"
    copy_credential = await _credential(db_session, copy_id)
    copy_reference = _reference(copy_credential)
    assert belongs_to_workspace(copy_reference, target.id)
    assert await resolve_secret(db_session, copy_reference) == SERVICE_ACCOUNT_JSON
    resource_count = await db_session.scalar(
        select(func.count())
        .select_from(IntegrationResource)
        .where(IntegrationResource.connection_id == copy_id)
    )
    assert resource_count == 0

    async with get_maintenance_async_db_session_factory()() as maintenance_db:
        audits = (
            await maintenance_db.scalars(
                select(AuditEvent).where(
                    AuditEvent.resource_type == "integration_connection",
                    AuditEvent.actor_id == str(user.id),
                )
            )
        ).all()
    reuse_audits = [
        event
        for event in audits
        if "reused_from_connection_id" in event.details
        or "key_copied_to_workspace_id" in event.details
    ]
    assert sorted(str(event.workspace_id) for event in reuse_audits) == sorted(
        [str(source_workspace.id), str(target.id)]
    )
    assert PRIVATE_KEY not in json.dumps([event.details for event in audits])
    assert PRIVATE_KEY not in caplog.text

    again = await db_async_client.get(
        "/api/v1/integrations/connections/reusable-keys",
        headers=target_headers,
        params={"provider_key": "bigquery"},
    )
    assert again.json() == []

    disconnected = await db_async_client.post(
        f"/api/v1/integrations/connections/{copy_id}/revoke",
        headers=target_headers,
    )
    assert disconnected.status_code == 200, disconnected.text
    with pytest.raises(IntegrationCredentialUnavailableError):
        await resolve_secret(db_session, copy_reference)
    await set_session_tenant_context(db_session, workspace_id=source_workspace.id, user_id=user.id)
    source_credential = await _credential(db_session, source_id)
    assert source_credential.revoked_at is None
    assert await resolve_secret(db_session, _reference(source_credential)) == SERVICE_ACCOUNT_JSON


async def test_admin_of_target_only_is_offered_nothing_and_cannot_request_by_id(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
) -> None:
    source_id = await _connect_bigquery(db_async_client, integration_identity["headers"])
    member, _, _, member_headers = await create_identity(
        db_session,
        role=WorkspaceRole.MEMBER,
        workspace=integration_identity["workspace"],
    )
    target = await _add_workspace(db_session, member.id, role=WorkspaceRole.ADMIN)
    target_headers = {**member_headers, "X-Workspace": target.slug}

    listed = await db_async_client.get(
        "/api/v1/integrations/connections/reusable-keys",
        headers=target_headers,
        params={"provider_key": "bigquery"},
    )
    reused = await db_async_client.post(
        "/api/v1/integrations/connections/reuse-key",
        headers=target_headers,
        json={"source_connection_id": source_id},
    )

    assert listed.status_code == 200
    assert listed.json() == []
    assert reused.status_code == 404


async def test_member_of_target_cannot_reuse_a_key(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
) -> None:
    source_id = await _connect_bigquery(db_async_client, integration_identity["headers"])
    target = await _add_workspace(
        db_session, integration_identity["user"].id, role=WorkspaceRole.MEMBER
    )

    reused = await db_async_client.post(
        "/api/v1/integrations/connections/reuse-key",
        headers={**integration_identity["headers"], "X-Workspace": target.slug},
        json={"source_connection_id": source_id},
    )

    assert reused.status_code == 403


async def test_oauth_personal_and_revoked_connections_are_not_found(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
) -> None:
    user = integration_identity["user"]
    source_workspace = integration_identity["workspace"]
    revoked_id = await _connect_bigquery(db_async_client, integration_identity["headers"])
    revoked = await db_async_client.post(
        f"/api/v1/integrations/connections/{revoked_id}/revoke",
        headers=integration_identity["headers"],
    )
    assert revoked.status_code == 200, revoked.text
    await set_session_tenant_context(db_session, workspace_id=source_workspace.id, user_id=user.id)
    oauth_credential = await store_oauth_credential(
        db_session,
        provider_key="google_ads",
        token_payload={"access_token": "access", "refresh_token": "refresh", "expires_in": 3600},
        external_principal_id="oauth-principal",
        external_principal_label=None,
        granted_scopes=[],
        owner_workspace_id=source_workspace.id,
    )
    oauth = IntegrationConnection(
        provider_key="google_ads",
        label="Signed in",
        owner_workspace_id=source_workspace.id,
        credential_id=oauth_credential.id,
        connected_by_user_id=user.id,
        status="active",
    )
    personal_credential = await store_oauth_credential(
        db_session,
        provider_key="gmail",
        token_payload={"access_token": "access", "refresh_token": "refresh", "expires_in": 3600},
        external_principal_id="personal-principal",
        external_principal_label=None,
        granted_scopes=[],
        owner_user_id=user.id,
    )
    personal = IntegrationConnection(
        provider_key="gmail",
        label="Mine",
        owner_user_id=user.id,
        credential_id=personal_credential.id,
        connected_by_user_id=user.id,
        status="active",
    )
    db_session.add_all([oauth, personal])
    await db_session.commit()
    target = await _add_workspace(db_session, user.id, role=WorkspaceRole.OWNER)

    for connection_id in (str(oauth.id), str(personal.id), revoked_id):
        response = await db_async_client.post(
            "/api/v1/integrations/connections/reuse-key",
            headers={**integration_identity["headers"], "X-Workspace": target.slug},
            json={"source_connection_id": connection_id},
        )
        assert response.status_code == 404, connection_id


async def test_copied_secret_is_deleted_when_the_connection_insert_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = import_module("services.integrations.connections.reuse_connection_key")
    workspace_id = uuid4()
    written = SecretReference(provider="local", name="copied-secret", version="1")
    deleted: list[SecretReference] = []
    source = SimpleNamespace(
        connection_id=uuid4(),
        workspace_id=uuid4(),
        provider_key="airtable",
        label="Agency",
        auth_mode="api_key",
        reference=SecretReference(provider="local", name="source-secret", version="1"),
        principal_fingerprint="f" * 64,
        principal_label=None,
    )

    async def load_source(**kwargs):
        return source

    async def resolve(*args, **kwargs):
        return "token-value"

    async def write(*args, **kwargs):
        return written

    async def fail_create(*args, **kwargs):
        raise RuntimeError("connection insert failed")

    async def delete(db, ref, **kwargs):
        deleted.append(ref)
        return True

    monkeypatch.setattr(module, "_load_source_key", load_source)
    monkeypatch.setattr(module, "resolve_secret", resolve)
    monkeypatch.setattr(module, "write_secret", write)
    monkeypatch.setattr(module, "_create_connection", fail_create)
    monkeypatch.setattr(module, "delete_secret", delete)

    with pytest.raises(RuntimeError, match="connection insert failed"):
        await module.reuse_connection_key(
            object(),
            actor=SimpleNamespace(id=uuid4()),
            workspace=SimpleNamespace(id=workspace_id),
            source_connection_id=source.connection_id,
        )

    assert deleted == [written]


async def _connect_airtable_with_copies(
    db_session: AsyncSession,
    client: AsyncClient,
    identity: dict[str, object],
) -> tuple[str, dict[str, str], Workspace, Workspace]:
    connected = await client.post(
        "/api/v1/integrations/connections/api-key",
        headers=identity["headers"],
        json={"provider_key": "airtable", "label": "Agency", "api_key": "initial-token"},
    )
    assert connected.status_code == 200, connected.text
    copies: list[Workspace] = []
    for name in ("Client B", "Client C"):
        target = await _add_workspace(
            db_session, identity["user"].id, role=WorkspaceRole.ADMIN, name=name
        )
        reused = await client.post(
            "/api/v1/integrations/connections/reuse-key",
            headers={**identity["headers"], "X-Workspace": target.slug},
            json={"source_connection_id": connected.json()["id"]},
        )
        assert reused.status_code == 200, reused.text
        copies.append(target)
    return connected.json()["id"], identity["headers"], copies[0], copies[1]


async def _copy_reference(db: AsyncSession, workspace: Workspace, user_id) -> SecretReference:
    await set_session_tenant_context(db, workspace_id=workspace.id, user_id=user_id)
    credential = await db.scalar(
        select(ExternalCredential)
        .join(IntegrationConnection, IntegrationConnection.credential_id == ExternalCredential.id)
        .where(IntegrationConnection.owner_workspace_id == workspace.id)
        .execution_options(populate_existing=True)
    )
    return _reference(credential)


async def test_replacement_updates_copies_only_where_the_actor_still_manages(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
) -> None:
    user = integration_identity["user"]
    source_id, headers, managed, demoted = await _connect_airtable_with_copies(
        db_session, db_async_client, integration_identity
    )
    managed_before = await _copy_reference(db_session, managed, user.id)
    async with get_maintenance_async_db_session_factory()() as maintenance_db:
        await maintenance_db.execute(
            update(WorkspaceMembership)
            .where(
                WorkspaceMembership.workspace_id == demoted.id,
                WorkspaceMembership.user_id == user.id,
            )
            .values(role=WorkspaceRole.MEMBER)
        )
        await maintenance_db.commit()

    listed = await db_async_client.get(
        f"/api/v1/integrations/connections/{source_id}/copies", headers=headers
    )
    replaced = await db_async_client.put(
        f"/api/v1/integrations/connections/{source_id}/credential",
        headers=headers,
        json={"api_key": "replacement-token", "update_copies": True},
    )

    assert listed.status_code == 200, listed.text
    assert [copy["workspace_name"] for copy in listed.json()] == ["Client B"]
    assert replaced.status_code == 200, replaced.text
    body = replaced.json()
    assert [copy["workspace_name"] for copy in body["copies_updated"]] == ["Client B"]
    assert body["copies_not_updated"] == []
    assert "Client C" not in replaced.text
    assert "replacement-token" not in replaced.text
    managed_after = await _copy_reference(db_session, managed, user.id)
    assert managed_after.name == managed_before.name
    assert await resolve_secret(db_session, managed_after) == "replacement-token"
    with pytest.raises(IntegrationCredentialUnavailableError):
        await resolve_secret(db_session, managed_before)
    assert await resolve_secret(
        db_session, await _copy_reference(db_session, demoted, user.id)
    ) == ("initial-token")


async def test_a_failed_copy_leaves_the_other_copies_and_its_own_key_unchanged(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = integration_identity["user"]
    source_id, headers, updated, refused = await _connect_airtable_with_copies(
        db_session, db_async_client, integration_identity
    )
    module = import_module("services.integrations.connections.replace_credential")
    original_write = module.write_secret

    async def write(db, **kwargs):
        if kwargs.get("workspace_id") == refused.id:
            raise RuntimeError("secrets provider refused")
        return await original_write(db, **kwargs)

    monkeypatch.setattr(module, "write_secret", write)

    replaced = await db_async_client.put(
        f"/api/v1/integrations/connections/{source_id}/credential",
        headers=headers,
        json={"api_key": "replacement-token", "update_copies": True},
    )

    assert replaced.status_code == 200, replaced.text
    body = replaced.json()
    assert [copy["workspace_name"] for copy in body["copies_updated"]] == ["Client B"]
    assert [copy["workspace_name"] for copy in body["copies_not_updated"]] == ["Client C"]
    assert body["owner_workspace_id"] == str(integration_identity["workspace"].id)
    for workspace, expected in ((updated, "replacement-token"), (refused, "initial-token")):
        reference = await _copy_reference(db_session, workspace, user.id)
        assert await resolve_secret(db_session, reference) == expected


async def test_new_workspace_copies_the_pasted_keys_of_a_workspace_the_actor_manages(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
) -> None:
    user = integration_identity["user"]
    source = integration_identity["workspace"]
    await _connect_bigquery(db_async_client, integration_identity["headers"])

    created = await db_async_client.post(
        "/api/v1/workspaces/",
        headers=integration_identity["headers"],
        json={"name": "Client D", "copy_connections_from_workspace_id": str(source.id)},
    )

    assert created.status_code == 201, created.text
    body = created.json()
    assert body["connections_copied"] == ["Agency Data"]
    assert body["connections_not_copied"] == []
    assert PRIVATE_KEY not in created.text
    await set_session_tenant_context(db_session, workspace_id=body["id"], user_id=user.id)
    copies = (
        await db_session.scalars(
            select(IntegrationConnection).where(
                IntegrationConnection.owner_workspace_id == body["id"]
            )
        )
    ).all()
    assert [copy.status for copy in copies] == ["discovery_pending"]
    copy_reference = _reference(await _credential(db_session, copies[0].id))
    assert belongs_to_workspace(copy_reference, body["id"])
    assert await resolve_secret(db_session, copy_reference) == SERVICE_ACCOUNT_JSON


async def test_new_workspace_cannot_copy_from_a_workspace_the_actor_only_belongs_to(
    db_session: AsyncSession,
    db_async_client: AsyncClient,
    integration_identity: dict[str, object],
) -> None:
    source = integration_identity["workspace"]
    await _connect_bigquery(db_async_client, integration_identity["headers"])
    _, _, _, member_headers = await create_identity(
        db_session, role=WorkspaceRole.MEMBER, workspace=source
    )

    created = await db_async_client.post(
        "/api/v1/workspaces/",
        headers=member_headers,
        json={"name": "Member Copy", "copy_connections_from_workspace_id": str(source.id)},
    )

    assert created.status_code == 403
    async with get_maintenance_async_db_session_factory()() as maintenance_db:
        assert (
            await maintenance_db.scalar(
                select(func.count()).select_from(Workspace).where(Workspace.name == "Member Copy")
            )
            == 0
        )
