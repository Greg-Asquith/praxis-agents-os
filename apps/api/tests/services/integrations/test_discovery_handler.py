# apps/api/tests/services/integrations/test_discovery_handler.py

"""Discovery job enqueue and terminal notification behavior."""

import asyncio
from collections.abc import AsyncIterator
from importlib import import_module

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.settings import settings
from models.integrations import (
    ExternalCredential,
    IntegrationConnection,
    IntegrationDiscoveryRun,
)
from models.jobs import Job
from models.notification import Notification
from models.user import User
from models.workspace import Workspace
from services.integrations.discovery.enqueue_discovery import enqueue_discovery
from services.integrations.discovery.handlers import discover_resources
from services.integrations.discovery.recover_orphaned import recover_orphaned_discoveries
from tests.factories import (
    build_external_credential,
    build_integration_connection,
    build_user,
    build_workspace,
)
from workers.prompt_jobs import PromptJobLane


async def test_enqueue_discovery_deduplicates_in_flight_work(
    db_session: AsyncSession,
    discovery_connection: dict[str, object],
) -> None:
    connection = discovery_connection["connection"]
    first = await enqueue_discovery(db_session, connection=connection)
    second = await enqueue_discovery(db_session, connection=connection)
    assert first.id == second.id
    assert first.initiated_by_user_id is None


async def test_recover_orphaned_discovery_recreates_missing_work(
    db_session: AsyncSession,
    discovery_connection: dict[str, object],
) -> None:
    connection = discovery_connection["connection"]

    assert await recover_orphaned_discoveries(db_session) == 1
    assert await recover_orphaned_discoveries(db_session) == 0

    job = await db_session.scalar(
        select(Job).where(
            Job.kind == "integrations.discover_resources",
            Job.subject_id == connection.id,
        )
    )
    assert job is not None
    assert job.status == "pending"


async def test_terminal_handler_failure_cannot_leave_pending_status(
    db_session: AsyncSession,
    discovery_connection: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = discovery_connection["connection"]
    job = Job(
        kind="integrations.discover_resources",
        workspace_id=connection.owner_workspace_id,
        subject_type="integration_connection",
        subject_id=connection.id,
        content_hash="terminal-before-discovery",
        payload={},
        attempts=1,
        max_attempts=1,
    )
    db_session.add(job)
    await db_session.flush()
    handlers_module = import_module("services.integrations.discovery.handlers")

    async def fail_before_discovery(*args, **kwargs):
        raise RuntimeError("worker setup failed")

    monkeypatch.setattr(handlers_module, "run_discovery", fail_before_discovery)

    with pytest.raises(RuntimeError, match="worker setup failed"):
        await discover_resources(db_session, job)

    await db_session.refresh(connection)
    failed_run = await db_session.scalar(
        select(IntegrationDiscoveryRun).where(IntegrationDiscoveryRun.job_id == job.id)
    )
    assert connection.status == "error"
    assert failed_run is not None
    assert failed_run.status == "failed"
    assert failed_run.error_code == "RuntimeError"


async def test_handler_notifies_only_on_final_attempt(
    db_session: AsyncSession,
    discovery_connection: dict[str, object],
) -> None:
    connection = discovery_connection["connection"]
    provider = discovery_connection["provider"]
    provider["error"] = RuntimeError("still failing")
    job = Job(
        kind="integrations.discover_resources",
        workspace_id=connection.owner_workspace_id,
        subject_type="integration_connection",
        subject_id=connection.id,
        content_hash="handler-final-attempt",
        payload={},
        attempts=1,
        max_attempts=2,
    )
    db_session.add(job)
    await db_session.flush()

    with pytest.raises(RuntimeError):
        await discover_resources(db_session, job)
    count = await db_session.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.notification_type == "integration_discovery_failed")
    )
    assert count == 0

    job.attempts = 2
    with pytest.raises(RuntimeError):
        await discover_resources(db_session, job)
    notes = list(
        (
            await db_session.scalars(
                select(Notification).where(
                    Notification.notification_type == "integration_discovery_failed"
                )
            )
        ).all()
    )
    assert len(notes) == 1
    assert notes[0].recipient_user_id == connection.connected_by_user_id


@pytest_asyncio.fixture
async def committed_discovery(
    committed_db_session_factory, discovery_provider: dict[str, object]
) -> AsyncIterator[Job]:
    """One committed discovery job on its last attempt, whose provider never answers."""
    user = build_user(email="discovery-timeout@example.com")
    workspace = build_workspace(slug="discovery-timeout")
    credential = build_external_credential(
        auth_mode="api_key",
        access_token_encrypted=None,
        secret_provider="local_env",  # noqa: S106 - inert test reference metadata
        secret_name="test-secret",  # noqa: S106 - inert test reference metadata
        secret_version="latest",  # noqa: S106 - inert test reference metadata
    )
    async with committed_db_session_factory() as setup:
        setup.add_all([user, workspace, credential])
        await setup.flush()
        connection = build_integration_connection(
            credential=credential,
            user=user,
            workspace=workspace,
            status="discovery_pending",
        )
        setup.add(connection)
        await setup.flush()
        job = await enqueue_discovery(setup, connection=connection)
        job.max_attempts = 1
        job.priority = -1
        await setup.commit()
    discovery_provider["block"] = True
    try:
        yield job
    finally:
        async with committed_db_session_factory() as cleanup:
            await cleanup.execute(
                delete(Notification).where(Notification.recipient_user_id == user.id)
            )
            await cleanup.execute(delete(Job).where(Job.subject_id == connection.id))
            await cleanup.execute(
                delete(IntegrationConnection).where(IntegrationConnection.id == connection.id)
            )
            await cleanup.execute(
                delete(ExternalCredential).where(ExternalCredential.id == credential.id)
            )
            await cleanup.execute(delete(Workspace).where(Workspace.id == workspace.id))
            await cleanup.execute(delete(User).where(User.id == user.id))
            await cleanup.commit()


async def test_terminal_worker_timeout_persists_failure_lifecycle(
    committed_db_session_factory,
    committed_discovery: Job,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from workers.job_runner import run_once

    monkeypatch.setattr(settings, "INTEGRATIONS_DISCOVERY_TIMEOUT_SECONDS", 0.01)

    assert await run_once(owner_instance_id="discovery-timeout-worker") >= 1

    async with committed_db_session_factory() as verify:
        job = await verify.get(Job, committed_discovery.id)
        connection = await verify.get(IntegrationConnection, committed_discovery.subject_id)
        failed_run = await verify.scalar(
            select(IntegrationDiscoveryRun).where(
                IntegrationDiscoveryRun.job_id == job.id,
                IntegrationDiscoveryRun.status == "failed",
            )
        )
        notifications = await verify.scalar(
            select(func.count())
            .select_from(Notification)
            .where(
                Notification.notification_type == "integration_discovery_failed",
                Notification.recipient_user_id == connection.connected_by_user_id,
            )
        )
        assert (job.status, job.last_error_code) == ("failed", "handler_timeout")
        assert connection.status == "error"
        assert failed_run is not None
        assert failed_run.error_code == "handler_timeout"
        assert notifications == 1


async def test_an_api_shutdown_requeues_discovery_without_failing_the_connection(
    committed_db_session_factory,
    committed_discovery: Job,
    discovery_provider: dict[str, object],
) -> None:
    lane = PromptJobLane()
    lane.start()
    await asyncio.wait_for(discovery_provider["started"].wait(), timeout=30)

    await asyncio.wait_for(lane.stop(), timeout=30)

    async with committed_db_session_factory() as verify:
        job = await verify.get(Job, committed_discovery.id)
        connection = await verify.get(IntegrationConnection, committed_discovery.subject_id)
        runs = await verify.scalar(
            select(func.count())
            .select_from(IntegrationDiscoveryRun)
            .where(IntegrationDiscoveryRun.job_id == job.id)
        )
        assert (job.status, job.attempts) == ("pending", 0)
        assert (connection.status, runs) == ("discovery_pending", 0)
