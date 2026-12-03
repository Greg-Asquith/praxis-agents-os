# apps/api/tests/services/kb/test_integration_container_import.py

"""Knowledge Base container import service tests."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import (
    get_async_db_session_factory,
    get_maintenance_async_db_session_factory,
    set_session_tenant_context,
)
from core.exceptions.general import NotFoundError
from core.exceptions.integration import IntegrationPermissionError
from core.settings import settings
from models.audit_event import AuditEvent
from models.integrations import IntegrationResource
from models.jobs import Job
from models.kb import KBDocument, KBIntegrationSourceExclusion, KBSyncedContainer
from models.notification import Notification
from models.workspace import WorkspaceMembership, WorkspaceRole
from services.integrations.plugin import (
    PROVIDER_PLUGINS,
    KnowledgeSourceSearchPage,
    KnowledgeSourceSearchResult,
)
from services.jobs.domain import JOB_STATUS_PENDING, JOB_STATUS_RUNNING, JOB_STATUS_SUCCEEDED
from services.kb.integration_sources import (
    import_integration_container,
    notify_container_import_failure,
    queue_integration_container_import,
)
from services.kb.integration_sources.utils import queue_synced_container_check
from services.kb.reconcile_sources import reconcile_kb_sources
from services.kb.schemas import KBIntegrationContainerImportRequest
from services.kb.sweep_deleted_documents import sweep_deleted_kb_documents
from services.kb.synced_containers import (
    list_synced_containers,
    queue_synced_container_check_now,
    stop_synced_container,
)
from tests.factories import (
    build_external_credential,
    build_integration_connection,
    build_integration_resource,
    build_user,
    build_workspace_membership,
)
from tests.services.kb.conftest import KBActors

pytestmark = pytest.mark.asyncio

ROOT = {"folder_id": "root"}


def _file(name: str) -> KnowledgeSourceSearchResult:
    return KnowledgeSourceSearchResult(
        reference={"file_id": name},
        external_id=name,
        title=f"{name}.docx",
        url=f"https://example.com/files/{name}",
        source_updated_at=None,
    )


def _folder(name: str, *, importable: bool = False) -> KnowledgeSourceSearchResult:
    return KnowledgeSourceSearchResult(
        reference={"folder_id": name},
        external_id=name,
        title=name,
        url=f"https://example.com/folders/{name}",
        source_updated_at=None,
        importable=importable,
        browsable=True,
    )


@dataclass
class Tree:
    """Pages of children by folder ID, with a hook that runs after each browse."""

    pages: dict[str, list[KnowledgeSourceSearchPage]]
    browsed: list[str] = field(default_factory=list)
    in_transaction: list[bool] = field(default_factory=list)
    after_browse: Callable[[AsyncSession], Awaitable[None]] | None = None


@dataclass(frozen=True)
class ContainerScenario:
    membership: WorkspaceMembership
    resource: IntegrationResource
    tree: Tree


async def _scenario(
    db: AsyncSession,
    actors: KBActors,
    monkeypatch: pytest.MonkeyPatch,
    pages: dict[str, list[KnowledgeSourceSearchPage]],
) -> ContainerScenario:
    membership = build_workspace_membership(
        workspace_id=actors.workspace.id,
        user_id=actors.user.id,
        role=WorkspaceRole.MEMBER,
    )
    credential = build_external_credential(provider_key="notion")
    connection = build_integration_connection(
        credential=credential,
        user=actors.user,
        owner_user_id=actors.user.id,
        status="active",
    )
    resource = build_integration_resource(
        connection=connection,
        resource_type="notion_workspace",
        external_id="workspace-id",
        display_name="Example workspace",
        availability="available",
    )
    db.add_all([membership, credential, connection, resource])
    await db.flush()
    tree = Tree(pages=pages)

    async def browse(db, connection, resource, parent, cursor, limit):
        del connection, resource, limit
        tree.browsed.append(f"{parent['folder_id']}:{cursor or 0}")
        tree.in_transaction.append(db.in_transaction())
        if tree.after_browse is not None:
            await tree.after_browse(db)
        return tree.pages[parent["folder_id"]][int(cursor or 0)]

    async def forbidden(*args, **kwargs):
        raise AssertionError("A container import must not preview or fetch a source")

    plugin = PROVIDER_PLUGINS["notion"]
    assert plugin.knowledge_source is not None
    monkeypatch.setitem(
        PROVIDER_PLUGINS,
        "notion",
        replace(
            plugin,
            knowledge_source=replace(
                plugin.knowledge_source, browse=browse, preview=forbidden, fetch=forbidden
            ),
        ),
    )
    return ContainerScenario(membership=membership, resource=resource, tree=tree)


def _request() -> Request:
    return Request({"type": "http", "method": "POST", "path": "/kb", "headers": []})


async def _queue(
    db: AsyncSession,
    actors: KBActors,
    scenario: ContainerScenario,
    *,
    recursive: bool = False,
    is_private: bool = True,
    keep_in_sync: bool = False,
) -> Job:
    queued = await queue_integration_container_import(
        db,
        request=_request(),
        actor=actors.user,
        workspace=actors.workspace,
        membership=scenario.membership,
        payload=KBIntegrationContainerImportRequest(
            integration_resource_id=scenario.resource.id,
            container=ROOT,
            title="Policies",
            recursive=recursive,
            is_private=is_private,
            keep_in_sync=keep_in_sync,
        ),
    )
    job = await db.get(Job, queued.job_id)
    assert job is not None
    return job


async def _run_job(db: AsyncSession, actors: KBActors, job: Job) -> None:
    """Runs one claimed import on a workspace-only job session."""
    await db.commit()
    async with get_async_db_session_factory()() as job_db:
        await set_session_tenant_context(job_db, workspace_id=actors.workspace.id)
        running = await job_db.get(Job, job.id)
        running.status = JOB_STATUS_RUNNING
        await job_db.flush()
        await import_integration_container(job_db, running)
        running.status = JOB_STATUS_SUCCEEDED
        await job_db.commit()


async def _run(
    db: AsyncSession,
    actors: KBActors,
    scenario: ContainerScenario,
    *,
    recursive: bool = False,
) -> Notification:
    """Queues and runs one import, returning its notification."""
    job = await _queue(db, actors, scenario, recursive=recursive)
    await _run_job(db, actors, job)
    notification = await db.scalar(
        select(Notification).where(Notification.payload["job_id"].astext == str(job.id))
    )
    assert notification is not None
    assert notification.recipient_user_id == actors.user.id
    return notification


async def _sync(
    db: AsyncSession,
    actors: KBActors,
    scenario: ContainerScenario,
    *,
    is_private: bool = True,
) -> KBSyncedContainer:
    """Imports the root container with sync on and returns its synced row."""
    job = await _queue(db, actors, scenario, is_private=is_private, keep_in_sync=True)
    await _run_job(db, actors, job)
    synced = await db.scalar(select(KBSyncedContainer).execution_options(populate_existing=True))
    assert synced is not None
    assert job.payload["synced_container_id"] == str(synced.id)
    return synced


async def _check(db: AsyncSession, actors: KBActors, synced: KBSyncedContainer) -> None:
    """Runs one check of a synced container, as the scan queues it."""
    await _run_job(db, actors, await queue_synced_container_check(db, synced))
    await db.refresh(synced)


async def _pending_checks(db: AsyncSession) -> int:
    return len(
        (
            await db.scalars(
                select(Job.id).where(
                    Job.subject_type == "kb_synced_container", Job.status == JOB_STATUS_PENDING
                )
            )
        ).all()
    )


async def _notification_types(db: AsyncSession) -> list[str]:
    return list(
        await db.scalars(select(Notification.notification_type).order_by(Notification.created_at))
    )


async def _documents(db: AsyncSession, scenario: ContainerScenario) -> list[KBDocument]:
    return list(
        await db.scalars(
            select(KBDocument)
            .where(
                KBDocument.integration_resource_id == scenario.resource.id,
                KBDocument.deleted.is_(False),
            )
            .order_by(KBDocument.external_id)
        )
    )


async def test_import_creates_a_private_document_per_source_without_descending(
    db_session: AsyncSession,
    kb_actors: KBActors,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = await _scenario(
        db_session,
        kb_actors,
        monkeypatch,
        {
            "root": [
                KnowledgeSourceSearchPage(
                    items=(_file("a"), _folder("sub")), next_cursor="1", hidden_count=2
                ),
                KnowledgeSourceSearchPage(items=(_file("b"),)),
            ],
            "sub": [KnowledgeSourceSearchPage(items=(_file("c"),))],
        },
    )

    notification = await _run(db_session, kb_actors, scenario)

    documents = await _documents(db_session, scenario)
    assert [document.external_id for document in documents] == ["a", "b"]
    assert all(document.is_private for document in documents)
    assert documents[0].title == "a.docx"
    assert documents[0].created_by_user_id == kb_actors.user.id
    assert documents[0].source_sync_status == "pending"
    assert documents[0].meta == {"provider_key": "notion", "source_title": "a.docx"}
    assert scenario.tree.browsed == ["root:0", "root:1"]
    assert scenario.tree.in_transaction == [False, False]
    assert notification.notification_type == "kb_folder_import_finished"
    assert notification.payload["imported"] == 2
    assert notification.payload["not_supported"] == 2
    assert notification.payload["stop_reason"] is None
    ingest_jobs = await db_session.scalars(
        select(Job.subject_id).where(Job.kind == "kb.ingest_document")
    )
    assert {document.id for document in documents} <= set(ingest_jobs)
    audited = await db_session.scalar(
        select(AuditEvent).where(AuditEvent.resource_id == str(documents[0].id))
    )
    assert audited is not None
    assert audited.actor_id == str(kb_actors.user.id)


async def test_recursive_import_also_imports_a_browsable_source_and_enters_it_once(
    db_session: AsyncSession,
    kb_actors: KBActors,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = await _scenario(
        db_session,
        kb_actors,
        monkeypatch,
        {
            "root": [KnowledgeSourceSearchPage(items=(_folder("page", importable=True),))],
            # A shortcut back to the root must not restart the walk.
            "page": [KnowledgeSourceSearchPage(items=(_file("child"), _folder("root")))],
        },
    )

    await _run(db_session, kb_actors, scenario, recursive=True)

    documents = await _documents(db_session, scenario)
    assert [document.external_id for document in documents] == ["child", "page"]
    assert scenario.tree.browsed == ["root:0", "page:0"]


async def test_a_second_import_creates_no_duplicates(
    db_session: AsyncSession,
    kb_actors: KBActors,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = await _scenario(
        db_session,
        kb_actors,
        monkeypatch,
        {"root": [KnowledgeSourceSearchPage(items=(_file("a"), _file("b")))]},
    )
    await _run(db_session, kb_actors, scenario)
    scenario.tree.pages["root"] = [
        KnowledgeSourceSearchPage(items=(_file("a"), _file("b"), _file("c")))
    ]

    notification = await _run(db_session, kb_actors, scenario)

    documents = await _documents(db_session, scenario)
    assert [document.external_id for document in documents] == ["a", "b", "c"]
    assert notification.payload["imported"] == 1
    assert notification.payload["already_imported"] == 2


async def test_the_file_limit_stops_creating_documents_and_reports_the_remainder(
    db_session: AsyncSession,
    kb_actors: KBActors,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "KB_FOLDER_IMPORT_MAX_FILES", 2)
    scenario = await _scenario(
        db_session,
        kb_actors,
        monkeypatch,
        {
            "root": [
                KnowledgeSourceSearchPage(
                    items=(_file("a"), _file("b"), _file("c")), next_cursor="1"
                ),
                KnowledgeSourceSearchPage(items=(_file("d"),)),
            ]
        },
    )

    notification = await _run(db_session, kb_actors, scenario)

    assert [document.external_id for document in await _documents(db_session, scenario)] == [
        "a",
        "b",
    ]
    assert notification.payload["imported"] == 2
    assert notification.payload["over_limit"] == 2


async def test_write_access_removed_mid_walk_creates_no_further_documents(
    db_session: AsyncSession,
    kb_actors: KBActors,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = await _scenario(
        db_session,
        kb_actors,
        monkeypatch,
        {
            "root": [
                KnowledgeSourceSearchPage(items=(_file("a"),), next_cursor="1"),
                KnowledgeSourceSearchPage(items=(_file("b"),)),
            ]
        },
    )

    async def demote_on_second_page(db: AsyncSession) -> None:
        if len(scenario.tree.browsed) == 2:
            await db.execute(
                update(WorkspaceMembership)
                .where(WorkspaceMembership.id == scenario.membership.id)
                .values(role=WorkspaceRole.READ_ONLY)
            )
            await db.commit()

    scenario.tree.after_browse = demote_on_second_page

    notification = await _run(db_session, kb_actors, scenario)

    assert [document.external_id for document in await _documents(db_session, scenario)] == ["a"]
    assert notification.payload["stop_reason"] == "write_access"
    assert notification.payload["imported"] == 1


async def test_provider_access_lost_mid_walk_stops_and_reports_the_reason(
    db_session: AsyncSession,
    kb_actors: KBActors,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = await _scenario(
        db_session,
        kb_actors,
        monkeypatch,
        {"root": [KnowledgeSourceSearchPage(items=(_file("a"),), next_cursor="1")]},
    )

    async def deny_second_page(db: AsyncSession) -> None:
        del db
        if len(scenario.tree.browsed) == 2:
            raise IntegrationPermissionError("Forbidden", provider_key="notion")

    scenario.tree.after_browse = deny_second_page

    notification = await _run(db_session, kb_actors, scenario)

    assert [document.external_id for document in await _documents(db_session, scenario)] == ["a"]
    assert notification.title == "Folder import stopped"
    assert notification.payload["stop_reason"] == "access_lost"


async def test_queue_hides_providers_without_browse_and_other_users_resources(
    db_session: AsyncSession,
    kb_actors: KBActors,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = await _scenario(db_session, kb_actors, monkeypatch, {})
    job = await _queue(db_session, kb_actors, scenario)
    assert job.kind == "kb.import_integration_container"
    assert job.max_attempts == 1
    assert job.initiated_by_user_id == kb_actors.user.id
    assert job.payload["membership_id"] == str(scenario.membership.id)
    audit = await db_session.scalar(
        select(AuditEvent).where(AuditEvent.resource_id == str(scenario.resource.id))
    )
    assert audit is not None
    assert audit.details["job_id"] == str(job.id)

    plugin = PROVIDER_PLUGINS["notion"]
    assert plugin.knowledge_source is not None
    monkeypatch.setitem(
        PROVIDER_PLUGINS,
        "notion",
        replace(plugin, knowledge_source=replace(plugin.knowledge_source, browse=None)),
    )
    with pytest.raises(NotFoundError, match="can't be browsed"):
        await _queue(db_session, kb_actors, scenario)

    other_user = build_user(email=f"kb-container-{uuid4().hex}@example.com")
    other_membership = build_workspace_membership(
        workspace_id=kb_actors.workspace.id,
        user_id=other_user.id,
        role=WorkspaceRole.MEMBER,
    )
    db_session.add_all([other_user, other_membership])
    await db_session.flush()

    with pytest.raises(NotFoundError, match="Integration resource not found"):
        await _queue(
            db_session,
            KBActors(workspace=kb_actors.workspace, user=other_user),
            replace(scenario, membership=other_membership),
        )


async def test_a_check_imports_a_new_source_with_the_synced_privacy_and_stays_quiet(
    db_session: AsyncSession,
    kb_actors: KBActors,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = await _scenario(
        db_session,
        kb_actors,
        monkeypatch,
        {"root": [KnowledgeSourceSearchPage(items=(_file("a"),))]},
    )
    synced = await _sync(db_session, kb_actors, scenario, is_private=False)
    first_checked_at = synced.last_checked_at
    scenario.tree.pages["root"] = [KnowledgeSourceSearchPage(items=(_file("a"), _file("b")))]

    await _check(db_session, kb_actors, synced)

    documents = await _documents(db_session, scenario)
    assert [document.external_id for document in documents] == ["a", "b"]
    assert documents[1].is_private is False
    assert documents[1].created_by_user_id == kb_actors.user.id
    assert synced.last_status == "ready"
    assert synced.last_checked_at > first_checked_at
    assert await _notification_types(db_session) == ["kb_folder_import_finished"]


async def test_a_synced_container_keeps_a_deleted_document_out_before_and_after_retention(
    db_session: AsyncSession,
    kb_actors: KBActors,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = await _scenario(
        db_session,
        kb_actors,
        monkeypatch,
        {"root": [KnowledgeSourceSearchPage(items=(_file("a"), _file("b")))]},
    )
    synced = await _sync(db_session, kb_actors, scenario)
    deleted = (await _documents(db_session, scenario))[0]
    deleted.soft_delete(deleted_by=kb_actors.user.id, cascade=False)
    await db_session.flush()

    await _check(db_session, kb_actors, synced)
    assert [document.external_id for document in await _documents(db_session, scenario)] == ["b"]

    async with get_maintenance_async_db_session_factory()() as maintenance_db:
        swept = await sweep_deleted_kb_documents(
            maintenance_db,
            now=datetime.now(UTC) + timedelta(days=settings.KB_DELETED_RETENTION_DAYS + 1),
        )
        await maintenance_db.commit()
    assert swept == 1
    assert await db_session.scalar(select(KBIntegrationSourceExclusion.external_id)) == "a"

    await _check(db_session, kb_actors, synced)
    assert [document.external_id for document in await _documents(db_session, scenario)] == ["b"]


async def test_the_scan_queues_one_check_for_a_due_synced_container(
    db_session: AsyncSession,
    kb_actors: KBActors,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = await _scenario(
        db_session, kb_actors, monkeypatch, {"root": [KnowledgeSourceSearchPage(items=())]}
    )
    synced = await _sync(db_session, kb_actors, scenario)
    await db_session.commit()
    due = datetime.now(UTC) + timedelta(seconds=settings.KB_SOURCE_REFRESH_INTERVAL_SECONDS + 1)

    async with get_maintenance_async_db_session_factory()() as maintenance_db:
        await reconcile_kb_sources(maintenance_db)
        await maintenance_db.commit()
        assert await _pending_checks(maintenance_db) == 0

        await reconcile_kb_sources(maintenance_db, now=due)
        await reconcile_kb_sources(maintenance_db, now=due)
        await maintenance_db.commit()

    job = await db_session.scalar(select(Job).where(Job.subject_id == synced.id))
    assert await _pending_checks(db_session) == 1
    assert job.kind == "kb.import_integration_container"
    assert job.workspace_id == kb_actors.workspace.id
    assert job.initiated_by_user_id == kb_actors.user.id
    assert job.payload["membership_id"] is None


async def test_a_check_over_the_limit_queues_the_next_unless_it_stopped(
    db_session: AsyncSession,
    kb_actors: KBActors,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "KB_FOLDER_IMPORT_MAX_FILES", 1)
    scenario = await _scenario(
        db_session,
        kb_actors,
        monkeypatch,
        {"root": [KnowledgeSourceSearchPage(items=(_file("a"), _file("b"), _file("c")))]},
    )

    synced = await _sync(db_session, kb_actors, scenario)

    assert await _pending_checks(db_session) == 1

    async def deny(db: AsyncSession) -> None:
        del db
        raise IntegrationPermissionError("Forbidden", provider_key="notion")

    scenario.tree.after_browse = deny
    await _check(db_session, kb_actors, synced)

    assert synced.last_status == "access_lost"
    assert await _pending_checks(db_session) == 0
    assert [document.external_id for document in await _documents(db_session, scenario)] == ["a"]


async def test_a_check_without_write_access_creates_nothing_and_notifies_once(
    db_session: AsyncSession,
    kb_actors: KBActors,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = await _scenario(
        db_session,
        kb_actors,
        monkeypatch,
        {"root": [KnowledgeSourceSearchPage(items=(_file("a"),))]},
    )
    synced = await _sync(db_session, kb_actors, scenario)
    scenario.tree.pages["root"] = [KnowledgeSourceSearchPage(items=(_file("a"), _file("b")))]
    browsed = len(scenario.tree.browsed)
    await db_session.execute(
        update(WorkspaceMembership)
        .where(WorkspaceMembership.id == scenario.membership.id)
        .values(role=WorkspaceRole.READ_ONLY)
    )

    await _check(db_session, kb_actors, synced)
    await _check(db_session, kb_actors, synced)

    assert [document.external_id for document in await _documents(db_session, scenario)] == ["a"]
    assert len(scenario.tree.browsed) == browsed
    assert synced.last_status == "write_access"
    assert await _notification_types(db_session) == [
        "kb_folder_import_finished",
        "kb_folder_sync_paused",
    ]


async def test_a_check_that_fails_for_good_marks_the_container_and_notifies_once(
    db_session: AsyncSession,
    kb_actors: KBActors,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = await _scenario(
        db_session, kb_actors, monkeypatch, {"root": [KnowledgeSourceSearchPage(items=())]}
    )
    synced = await _sync(db_session, kb_actors, scenario)
    check = await queue_synced_container_check(db_session, synced)
    await db_session.commit()

    async with get_maintenance_async_db_session_factory()() as maintenance_db:
        failed = await maintenance_db.get(Job, check.id)
        await notify_container_import_failure(maintenance_db, failed)
        await notify_container_import_failure(maintenance_db, failed)
        await maintenance_db.commit()

    await db_session.refresh(synced)
    assert synced.last_status == "failed"
    assert await _notification_types(db_session) == [
        "kb_folder_import_finished",
        "kb_folder_sync_paused",
    ]


async def test_stopping_sync_keeps_the_documents_and_ends_the_checks(
    db_session: AsyncSession,
    kb_actors: KBActors,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = await _scenario(
        db_session,
        kb_actors,
        monkeypatch,
        {"root": [KnowledgeSourceSearchPage(items=(_file("a"),))]},
    )
    synced = await _sync(db_session, kb_actors, scenario)
    waiting = await queue_synced_container_check(db_session, synced)

    await stop_synced_container(
        db_session,
        request=_request(),
        actor=kb_actors.user,
        workspace=kb_actors.workspace,
        synced_container_id=synced.id,
    )
    scenario.tree.pages["root"] = [KnowledgeSourceSearchPage(items=(_file("a"), _file("b")))]
    await _run_job(db_session, kb_actors, waiting)
    async with get_maintenance_async_db_session_factory()() as maintenance_db:
        await reconcile_kb_sources(
            maintenance_db,
            now=datetime.now(UTC)
            + timedelta(seconds=settings.KB_SOURCE_REFRESH_INTERVAL_SECONDS + 1),
        )
        await maintenance_db.commit()

    assert [document.external_id for document in await _documents(db_session, scenario)] == ["a"]
    assert await _pending_checks(db_session) == 0
    listed = await list_synced_containers(
        db_session, actor=kb_actors.user, workspace=kb_actors.workspace
    )
    assert listed.items == []


async def test_synced_containers_are_hidden_from_another_member(
    db_session: AsyncSession,
    kb_actors: KBActors,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = await _scenario(
        db_session, kb_actors, monkeypatch, {"root": [KnowledgeSourceSearchPage(items=())]}
    )
    synced = await _sync(db_session, kb_actors, scenario)
    mine = await list_synced_containers(
        db_session, actor=kb_actors.user, workspace=kb_actors.workspace
    )
    assert [(item.id, item.provider_key, item.resource_name) for item in mine.items] == [
        (synced.id, "notion", "Example workspace")
    ]

    other_user = build_user(email=f"kb-synced-{uuid4().hex}@example.com")
    other_membership = build_workspace_membership(
        workspace_id=kb_actors.workspace.id,
        user_id=other_user.id,
        role=WorkspaceRole.MEMBER,
    )
    db_session.add_all([other_user, other_membership])
    await db_session.flush()
    await set_session_tenant_context(db_session, user_id=other_user.id)

    theirs = await list_synced_containers(
        db_session, actor=other_user, workspace=kb_actors.workspace
    )
    assert theirs.items == []
    with pytest.raises(NotFoundError, match="Synced folder not found"):
        await stop_synced_container(
            db_session,
            request=_request(),
            actor=other_user,
            workspace=kb_actors.workspace,
            synced_container_id=synced.id,
        )
    with pytest.raises(NotFoundError, match="Synced folder not found"):
        await queue_synced_container_check_now(
            db_session,
            request=_request(),
            actor=other_user,
            workspace=kb_actors.workspace,
            membership=other_membership,
            synced_container_id=synced.id,
        )
