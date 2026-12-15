# apps/api/tests/services/integrations/test_refresh_locking.py

"""Real-Postgres lock tests for OAuth refresh and the discovery that calls it."""

import asyncio
from datetime import UTC, datetime, timedelta
from importlib import import_module
from uuid import uuid4

import pytest
from sqlalchemy import delete, select

from core.database import (
    get_maintenance_async_db_session_factory,
    set_session_tenant_context,
)
from core.exceptions.integration import IntegrationAuthError
from models.audit_event import AuditEvent
from models.integrations import (
    ExternalCredential,
    IntegrationConnection,
    IntegrationDiscoveryRun,
)
from models.notification import Notification
from models.user import User
from models.workspace import Workspace
from services.integrations.credentials import ensure_fresh_credential, store_oauth_credential

pytestmark = pytest.mark.asyncio


async def test_concurrent_refresh_hits_provider_once(committed_db_session_factory) -> None:
    email = f"refresh-lock-{uuid4()}@example.com"
    slug = f"refresh-lock-{uuid4()}"
    async with committed_db_session_factory() as setup:
        user = User(email=email, display_name="Refresh lock", is_active=True)
        workspace = Workspace(slug=slug, name="Refresh lock", is_personal=False)
        setup.add_all([user, workspace])
        await setup.flush()
        await set_session_tenant_context(
            setup,
            workspace_id=workspace.id,
            user_id=user.id,
        )
        credential = await store_oauth_credential(
            setup,
            provider_key="test_provider",
            token_payload={
                "access_token": "old-access",
                "refresh_token": "single-use-refresh",
                "expires_in": 1,
            },
            external_principal_id=str(uuid4()),
            external_principal_label=None,
            granted_scopes=[],
            owner_workspace_id=workspace.id,
        )
        credential.token_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        connection = IntegrationConnection(
            provider_key="test_provider",
            label="Refresh lock",
            owner_workspace_id=workspace.id,
            credential_id=credential.id,
            connected_by_user_id=user.id,
            status="active",
        )
        setup.add(connection)
        await setup.commit()
        credential_id = credential.id
        connection_id = connection.id
        workspace_id = workspace.id
        user_id = user.id

    refresh_calls = 0

    async def refresh(_credential):
        nonlocal refresh_calls
        refresh_calls += 1
        await asyncio.sleep(0.05)
        return {
            "access_token": "rotated-access",
            "refresh_token": "rotated-refresh",
            "expires_in": 3600,
        }

    async def caller() -> str | None:
        async with committed_db_session_factory() as session:
            await set_session_tenant_context(
                session,
                workspace_id=workspace_id,
                user_id=user_id,
            )
            result = await ensure_fresh_credential(
                session,
                credential_id=credential_id,
                refresh_token=refresh,
            )
            await session.commit()
            return result.access_token

    try:
        assert await asyncio.gather(caller(), caller()) == [
            "rotated-access",
            "rotated-access",
        ]
        assert refresh_calls == 1
    finally:
        async with get_maintenance_async_db_session_factory()() as cleanup:
            await cleanup.execute(
                delete(Notification).where(Notification.recipient_user_id == user_id)
            )
            await cleanup.execute(
                delete(AuditEvent).where(
                    (AuditEvent.resource_id == str(credential_id))
                    | (AuditEvent.resource_id == str(connection_id))
                )
            )
            await cleanup.execute(
                delete(IntegrationConnection).where(IntegrationConnection.id == connection_id)
            )
            await cleanup.execute(
                delete(ExternalCredential).where(ExternalCredential.id == credential_id)
            )
            await cleanup.execute(delete(Workspace).where(Workspace.id == workspace_id))
            await cleanup.execute(delete(User).where(User.id == user_id))
            await cleanup.commit()

    async with get_maintenance_async_db_session_factory()() as verify:
        assert (
            await verify.scalar(
                select(ExternalCredential.id).where(ExternalCredential.id == credential_id)
            )
            is None
        )


async def test_auth_refresh_failure_survives_request_style_rollback(
    committed_db_session_factory,
) -> None:
    email = f"refresh-failure-{uuid4()}@example.com"
    slug = f"refresh-failure-{uuid4()}"
    async with committed_db_session_factory() as setup:
        user = User(email=email, display_name="Refresh failure", is_active=True)
        workspace = Workspace(slug=slug, name="Refresh failure", is_personal=False)
        setup.add_all([user, workspace])
        await setup.flush()
        await set_session_tenant_context(
            setup,
            workspace_id=workspace.id,
            user_id=user.id,
        )
        credential = await store_oauth_credential(
            setup,
            provider_key="test_provider",
            token_payload={
                "access_token": "old-access",
                "refresh_token": "invalid-refresh",
                "expires_in": 1,
            },
            external_principal_id=str(uuid4()),
            external_principal_label=None,
            granted_scopes=[],
            owner_workspace_id=workspace.id,
        )
        credential.token_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        connection = IntegrationConnection(
            provider_key="test_provider",
            label="Refresh failure",
            owner_workspace_id=workspace.id,
            credential_id=credential.id,
            connected_by_user_id=user.id,
            status="active",
        )
        setup.add(connection)
        await setup.commit()
        credential_id = credential.id
        connection_id = connection.id
        workspace_id = workspace.id
        user_id = user.id

    try:
        unrelated_workspace_id = uuid4()
        async with committed_db_session_factory() as request_db:
            await set_session_tenant_context(
                request_db,
                workspace_id=workspace_id,
                user_id=user_id,
            )
            request_db.add(
                Workspace(
                    id=unrelated_workspace_id,
                    slug=f"must-rollback-{unrelated_workspace_id}",
                    name="Must roll back",
                    is_personal=False,
                )
            )
            await request_db.flush()
            with pytest.raises(IntegrationAuthError):
                await ensure_fresh_credential(request_db, credential_id=credential_id)
            # Mirrors the request dependency's rollback after an exception escapes.
            await request_db.rollback()

        async with committed_db_session_factory() as verify:
            await set_session_tenant_context(
                verify,
                workspace_id=workspace_id,
                user_id=user_id,
            )
            durable_credential = await verify.get(ExternalCredential, credential_id)
            durable_connection = await verify.get(IntegrationConnection, connection_id)
            assert durable_credential is not None
            assert durable_credential.refresh_failure_count == 1
            assert durable_connection is not None
            assert durable_connection.status == "needs_reauth"
            assert await verify.get(Workspace, unrelated_workspace_id) is None
            assert (
                await verify.scalar(
                    select(AuditEvent.id).where(
                        AuditEvent.resource_id == str(credential_id),
                        AuditEvent.status == "failure",
                    )
                )
                is not None
            )
    finally:
        async with get_maintenance_async_db_session_factory()() as cleanup:
            await cleanup.execute(
                delete(Notification).where(Notification.recipient_user_id == user_id)
            )
            await cleanup.execute(
                delete(AuditEvent).where(
                    (AuditEvent.resource_id == str(credential_id))
                    | (AuditEvent.resource_id == str(connection_id))
                )
            )
            await cleanup.execute(
                delete(IntegrationConnection).where(IntegrationConnection.id == connection_id)
            )
            await cleanup.execute(
                delete(ExternalCredential).where(ExternalCredential.id == credential_id)
            )
            await cleanup.execute(delete(Workspace).where(Workspace.id == workspace_id))
            await cleanup.execute(delete(User).where(User.id == user_id))
            await cleanup.commit()


@pytest.mark.parametrize("refused_refresh", ["before_fetch", "after_provider_401"])
async def test_discovery_records_refused_refresh_without_waiting_on_its_own_lock(
    committed_db_session_factory,
    discovery_provider: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
    refused_refresh: str,
) -> None:
    async with committed_db_session_factory() as setup:
        user = User(
            email=f"discovery-lock-{uuid4()}@example.com", display_name="Lock", is_active=True
        )
        workspace = Workspace(slug=f"discovery-lock-{uuid4()}", name="Lock", is_personal=False)
        setup.add_all([user, workspace])
        await setup.flush()
        await set_session_tenant_context(setup, workspace_id=workspace.id, user_id=user.id)
        credential = await store_oauth_credential(
            setup,
            provider_key="test_provider",
            token_payload={
                "access_token": "test-secret",
                "refresh_token": "refused-refresh",
                "expires_in": 3600,
            },
            external_principal_id=str(uuid4()),
            external_principal_label=None,
            granted_scopes=[],
            owner_workspace_id=workspace.id,
        )
        if refused_refresh == "before_fetch":
            credential.token_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        connection = IntegrationConnection(
            provider_key="test_provider",
            label="Lock",
            owner_workspace_id=workspace.id,
            credential_id=credential.id,
            connected_by_user_id=user.id,
            status="discovery_pending",
        )
        setup.add(connection)
        await setup.commit()
        credential_id, connection_id = credential.id, connection.id
        workspace_id, user_id = workspace.id, user.id

    if refused_refresh == "after_provider_401":
        discovery_provider["error"] = IntegrationAuthError(
            "Token rejected", provider_key="test_provider", operation="discover_resources"
        )

    async def refuse(_credential):
        raise IntegrationAuthError(
            "OAuth token response was rejected",
            provider_key="test_provider",
            operation="oauth_token_refresh",
            error_code="google_sign_in_expired",
        )

    run_discovery_module = import_module("services.integrations.discovery.run_discovery")
    monkeypatch.setattr(run_discovery_module, "refresh_oauth_credential", refuse)

    try:
        async with committed_db_session_factory() as job_db:
            await set_session_tenant_context(job_db, workspace_id=workspace_id, user_id=user_id)
            with pytest.raises(IntegrationAuthError):
                async with asyncio.timeout(5):
                    await run_discovery_module.run_discovery(job_db, connection_id=connection_id)

        async with committed_db_session_factory() as verify:
            await set_session_tenant_context(verify, workspace_id=workspace_id, user_id=user_id)
            durable = await verify.get(IntegrationConnection, connection_id)
            assert durable is not None
            assert (durable.status, durable.status_reason) == (
                "needs_reauth",
                "google_sign_in_expired",
            )
            assert list(
                await verify.scalars(
                    select(IntegrationDiscoveryRun.error_code).where(
                        IntegrationDiscoveryRun.connection_id == connection_id
                    )
                )
            ) == ["auth"]
    finally:
        async with get_maintenance_async_db_session_factory()() as cleanup:
            await cleanup.execute(
                delete(Notification).where(Notification.recipient_user_id == user_id)
            )
            await cleanup.execute(
                delete(AuditEvent).where(
                    (AuditEvent.resource_id == str(credential_id))
                    | (AuditEvent.resource_id == str(connection_id))
                )
            )
            await cleanup.execute(
                delete(IntegrationDiscoveryRun).where(
                    IntegrationDiscoveryRun.connection_id == connection_id
                )
            )
            await cleanup.execute(
                delete(IntegrationConnection).where(IntegrationConnection.id == connection_id)
            )
            await cleanup.execute(
                delete(ExternalCredential).where(ExternalCredential.id == credential_id)
            )
            await cleanup.execute(delete(Workspace).where(Workspace.id == workspace_id))
            await cleanup.execute(delete(User).where(User.id == user_id))
            await cleanup.commit()
