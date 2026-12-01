# apps/api/tests/services/kb/test_integration_container_import.py

"""Knowledge Base container import service tests."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from uuid import uuid4

import pytest
from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_async_db_session_factory, set_session_tenant_context
from core.exceptions.general import NotFoundError
from core.exceptions.integration import IntegrationPermissionError
from core.settings import settings
from models.audit_event import AuditEvent
from models.integrations import IntegrationResource
from models.jobs import Job
from models.kb import KBDocument
from models.notification import Notification
from models.workspace import WorkspaceMembership, WorkspaceRole
from services.integrations.plugin import (
    PROVIDER_PLUGINS,
    KnowledgeSourceSearchPage,
    KnowledgeSourceSearchResult,
)
from services.jobs.domain import JOB_STATUS_SUCCEEDED
from services.kb.integration_sources import (
    import_integration_container,
    queue_integration_container_import,
)
from services.kb.schemas import KBIntegrationContainerImportRequest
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


async def _queue(
    db: AsyncSession,
    actors: KBActors,
    scenario: ContainerScenario,
    *,
    recursive: bool = False,
) -> Job:
    queued = await queue_integration_container_import(
        db,
        request=Request(
            {
                "type": "http",
                "method": "POST",
                "path": "/kb/documents/from-integration-container",
                "headers": [],
            }
        ),
        actor=actors.user,
        workspace=actors.workspace,
        membership=scenario.membership,
        payload=KBIntegrationContainerImportRequest(
            integration_resource_id=scenario.resource.id,
            container=ROOT,
            title="Policies",
            recursive=recursive,
        ),
    )
    job = await db.get(Job, queued.job_id)
    assert job is not None
    return job


async def _run(
    db: AsyncSession,
    actors: KBActors,
    scenario: ContainerScenario,
    *,
    recursive: bool = False,
) -> Notification:
    """Queues and runs one import on a workspace-only job session, returning its notification."""
    job = await _queue(db, actors, scenario, recursive=recursive)
    await db.commit()
    async with get_async_db_session_factory()() as job_db:
        await set_session_tenant_context(job_db, workspace_id=actors.workspace.id)
        running = await job_db.get(Job, job.id)
        await import_integration_container(job_db, running)
        # A finished job no longer absorbs the next request for the same container.
        running.status = JOB_STATUS_SUCCEEDED
        await job_db.commit()
    notification = await db.scalar(
        select(Notification).where(Notification.payload["job_id"].astext == str(job.id))
    )
    assert notification is not None
    assert notification.recipient_user_id == actors.user.id
    return notification


async def _documents(db: AsyncSession, scenario: ContainerScenario) -> list[KBDocument]:
    return list(
        await db.scalars(
            select(KBDocument)
            .where(KBDocument.integration_resource_id == scenario.resource.id)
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
