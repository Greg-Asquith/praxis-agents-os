# apps/api/tests/services/integrations/test_encryption_rotation.py

"""Credential root-key rotation convergence tests."""

import asyncio
import hashlib
from uuid import UUID, uuid4

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import delete, select

from core.database import (
    get_maintenance_async_db_session_factory,
    set_session_tenant_context,
)
from core.settings import settings
from models.audit_event import AuditEvent
from models.integrations import ExternalCredential
from models.jobs import Job
from services.integrations.credentials import store_oauth_credential
from services.integrations.utils import (
    ensure_credential_keys_loaded,
)
from services.jobs.handlers import rotate_credential_encryption as rotation_handler_module
from services.jobs.handlers.rotate_credential_encryption import rotate_credential_encryption
from tests.support.process_state import reset_credential_key_cache

pytestmark = pytest.mark.asyncio


def _limit_rotation_to(
    monkeypatch: pytest.MonkeyPatch,
    credential_id: UUID,
) -> None:
    calls = iter(([credential_id], []))

    async def list_candidate_ids(*args, **kwargs):
        return next(calls)

    monkeypatch.setattr(
        rotation_handler_module,
        "_list_rotation_candidate_ids",
        list_candidate_ids,
    )


async def test_rotation_reencrypts_under_newest_key_and_old_key_can_be_dropped(
    db_session,
    monkeypatch,
) -> None:
    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "CREDENTIAL_MASTER_KEYS", old_key)
    reset_credential_key_cache()
    owner_user_id = uuid4()
    await set_session_tenant_context(db_session, user_id=owner_user_id)
    credential = await store_oauth_credential(
        db_session,
        provider_key="test_provider",
        token_payload={"access_token": "access", "refresh_token": "refresh"},
        external_principal_id="rotation-principal",
        external_principal_label=None,
        granted_scopes=[],
        owner_user_id=owner_user_id,
    )
    old_key_id = credential.encryption_key_id
    _limit_rotation_to(monkeypatch, credential.id)

    monkeypatch.setattr(settings, "CREDENTIAL_MASTER_KEYS", f"{new_key},{old_key}")
    reset_credential_key_cache()
    await rotate_credential_encryption(db_session, Job(id=uuid4(), kind="rotation"))
    assert credential.encryption_key_id != old_key_id
    assert credential.access_token == "access"

    monkeypatch.setattr(settings, "CREDENTIAL_MASTER_KEYS", new_key)
    reset_credential_key_cache()
    await ensure_credential_keys_loaded(db_session)
    assert credential.access_token == "access"
    assert credential.refresh_token == "refresh"
    reset_credential_key_cache()


async def test_rotation_does_not_restamp_credential_revoked_while_waiting_for_lock(
    committed_db_session_factory,
    monkeypatch,
) -> None:
    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "CREDENTIAL_MASTER_KEYS", old_key)
    reset_credential_key_cache()
    owner_user_id = uuid4()
    async with committed_db_session_factory() as setup:
        await set_session_tenant_context(setup, user_id=owner_user_id)
        credential = await store_oauth_credential(
            setup,
            provider_key="test_provider",
            token_payload={"access_token": "access", "refresh_token": "refresh"},
            external_principal_id="concurrent-revocation",
            external_principal_label=None,
            granted_scopes=[],
            owner_user_id=owner_user_id,
        )
        await setup.commit()
        credential_id = credential.id
    _limit_rotation_to(monkeypatch, credential_id)

    monkeypatch.setattr(settings, "CREDENTIAL_MASTER_KEYS", f"{new_key},{old_key}")
    reset_credential_key_cache()
    new_key_id = hashlib.sha256(new_key.encode("ascii")).hexdigest()[:16]

    async def rotate() -> None:
        async with get_maintenance_async_db_session_factory()() as rotation_db:
            await rotate_credential_encryption(
                rotation_db,
                Job(id=uuid4(), kind="rotation"),
            )
            await rotation_db.commit()

    try:
        async with committed_db_session_factory() as revoke_db:
            await set_session_tenant_context(revoke_db, user_id=owner_user_id)
            locked = await revoke_db.scalar(
                select(ExternalCredential)
                .where(ExternalCredential.id == credential_id)
                .with_for_update()
            )
            assert locked is not None
            locked.crypto_shred()
            await revoke_db.flush()

            rotation_task = asyncio.create_task(rotate())
            await asyncio.sleep(0.05)
            assert not rotation_task.done()
            await revoke_db.commit()
            await rotation_task

        async with committed_db_session_factory() as verify:
            await set_session_tenant_context(verify, user_id=owner_user_id)
            revoked = await verify.get(ExternalCredential, credential_id)
            assert revoked is not None
            assert revoked.revoked_at is not None
            assert revoked.access_token_encrypted is None
            assert revoked.refresh_token_encrypted is None
            assert revoked.encryption_key_id is None
    finally:
        async with get_maintenance_async_db_session_factory()() as cleanup:
            await cleanup.execute(
                delete(AuditEvent).where(
                    (AuditEvent.resource_id == str(credential_id))
                    | (AuditEvent.details["encryption_key_id"].astext == new_key_id)
                )
            )
            await cleanup.execute(
                delete(ExternalCredential).where(ExternalCredential.id == credential_id)
            )
            await cleanup.commit()
        reset_credential_key_cache()
