# apps/api/tests/services/datasets/test_dataset_worker.py

"""Dataset worker isolation and limits, and the conversation boundary around datasets."""

import io
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.database import get_maintenance_async_db_session_factory, set_session_tenant_context
from core.exceptions.general import AppValidationError
from core.settings import settings
from models.conversation import Conversation
from models.conversation_dataset import ConversationDataset
from models.workspace import WorkspaceRole
from services.datasets.create_dataset import create_dataset
from services.datasets.query_datasets import query_conversation_datasets
from services.datasets.rows import encode_ndjson_rows, extract_dataset_rows
from services.datasets.sweep_expired_datasets import sweep_expired_datasets
from services.datasets.utils import dataset_storage_ref
from services.datasets.worker import (
    DatasetQueryError,
    DatasetWorkerPool,
    DatasetWorkerTimeoutError,
)
from services.documents.precheck import PackageLimits
from services.storage.errors import StorageNotFoundError
from services.storage.factory import get_storage_provider
from tests.factories import (
    build_conversation,
    build_user,
    build_workspace,
    build_workspace_membership,
)

_MIB = 1024 * 1024
_PACKAGE_LIMITS = PackageLimits(
    max_entries=5_000, max_uncompressed_bytes=200 * _MIB, max_compression_ratio=100
)


def _pool(*, timeout_seconds: float = 60.0) -> DatasetWorkerPool:
    return DatasetWorkerPool(
        workers=1,
        timeout_seconds=timeout_seconds,
        memory_max_mb=256,
        threads=2,
        limits=_PACKAGE_LIMITS,
    )


async def _conversations(db: AsyncSession, count: int) -> list[Conversation]:
    owner = build_user(email=f"datasets-{uuid4().hex[:8]}@example.com")
    workspace = build_workspace(slug=f"datasets-{uuid4().hex[:8]}", name="Datasets")
    db.add_all(
        [
            owner,
            workspace,
            build_workspace_membership(
                workspace_id=workspace.id, user_id=owner.id, role=WorkspaceRole.OWNER
            ),
        ]
    )
    await db.flush()
    await set_session_tenant_context(db, workspace_id=workspace.id, user_id=owner.id)
    conversations = [
        build_conversation(user=owner, workspace=workspace, title=f"Conversation {index}")
        for index in range(count)
    ]
    db.add_all(conversations)
    await db.flush()
    return conversations


async def _save(db: AsyncSession, conversation: Conversation, alias: str) -> ConversationDataset:
    created = await create_dataset(
        db,
        workspace_id=conversation.workspace_id,
        conversation_id=conversation.id,
        run_id=None,
        tool_call_id=None,
        tool_name="save_dataset",
        rows=[{"id": 1, "value": alias}],
        alias=alias,
    )
    return created.dataset


async def test_worker_refuses_sql_that_writes_or_leaves_its_tables_and_recovers_from_a_timeout():
    pool = _pool(timeout_seconds=1.5)
    try:
        rows = [{"campaign_id": f"c{i % 10}", "metrics": {"cost": i * 1.25}} for i in range(1_000)]
        parquet = await pool.ingest_rows(encode_ndjson_rows(rows))
        tables = [("gads", parquet.data), ("copy", parquet.data)]

        async def query(sql: str):
            return await pool.query(sql, datasets=tables, max_rows=10, max_bytes=_MIB)

        totals = await query(
            "SELECT campaign_id, sum(metrics.cost) AS cost FROM gads GROUP BY 1 ORDER BY 2 DESC"
        )
        assert totals.rows[0] == {"campaign_id": "c9", "cost": 63000.0}
        joined = await query("SELECT * FROM gads JOIN copy ON gads.campaign_id = copy.campaign_id")
        assert joined.columns == ["campaign_id", "metrics", "campaign_id_2", "metrics_2"]
        assert joined.truncated is True
        assert (await query("SELECT count(*) AS n FROM gads JOIN copy USING (campaign_id)")).rows

        for refused in (
            "SELECT * FROM read_csv('/etc/passwd')",
            "SELECT * FROM '/etc/passwd'",
            "COPY gads TO '/tmp/praxis-escape.csv'",
            "SET enable_external_access = true",
            "PRAGMA database_list",
            "INSTALL httpfs",
            "DROP TABLE gads",
            "SELECT 1; DROP TABLE gads",
            "SELECT CAST('NaN' AS DOUBLE) AS bad",
        ):
            with pytest.raises(DatasetQueryError):
                await query(refused)

        with pytest.raises(DatasetWorkerTimeoutError):
            await query(
                "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r WHERE n < 1e12) "
                "SELECT count(*) FROM r"
            )
        assert (await query("SELECT 42 AS answer")).rows == [{"answer": 42}]
    finally:
        await pool.close()


async def test_loaded_columns_keep_their_names_and_values():
    rows = [
        {f"metric_{index}": index for index in range(250)}
        | {"spend": 12.5, "day": "2026-04-03", "typed_by_hand": "03-04-2026"},
        {"spend": "N/A", "day": "2026-04-04", "typed_by_hand": "04-04-2026"},
    ]
    pool = _pool()
    try:
        parquet = await pool.ingest_rows(encode_ndjson_rows(rows))
        result = await pool.query(
            "SELECT spend, day + 1 AS next_day, typed_by_hand, metric_249 FROM wide ORDER BY day",
            datasets=[("wide", parquet.data)],
            max_rows=10,
            max_bytes=_MIB,
        )
    finally:
        await pool.close()

    # A mixed column is text without JSON quotes, and only an ISO date is read as a date.
    assert result.rows == [
        {
            "spend": "12.5",
            "next_day": "2026-04-04",
            "typed_by_hand": "03-04-2026",
            "metric_249": 249,
        },
        {
            "spend": "N/A",
            "next_day": "2026-04-05",
            "typed_by_hand": "04-04-2026",
            "metric_249": None,
        },
    ]


async def test_worker_loads_each_table_file_format():
    workbook = Workbook()
    workbook.active.append(["campaign", "spend"])
    workbook.active.append(["Brand", 12.5])
    workbook_bytes = io.BytesIO()
    workbook.save(workbook_bytes)
    saved_report = (
        b'{"results": [{"status": "success", "external_id": "1", "display_name": "Acme",'
        b' "data": {"currency_code": "GBP", "rows": [{"campaign": "Brand", "spend": 12.5}]}},'
        b' {"status": "error", "external_id": "2", "display_name": "Lost", "data": null}]}'
    )
    pool = _pool()
    try:
        sheet = await pool.ingest_file(workbook_bytes.getvalue(), file_format="xlsx", args={})
        delimited = await pool.ingest_file(
            b"campaign,spend\nBrand,12.5\n,\n", file_format="csv", args={}
        )
        report = await pool.ingest_file(saved_report, file_format="json", args={})
        with pytest.raises(DatasetQueryError, match="header_row"):
            await pool.ingest_file(b"a\n1\n", file_format="csv", args={"header_row": 2})
    finally:
        await pool.close()

    assert sheet.sample_rows == delimited.sample_rows == [{"campaign": "Brand", "spend": 12.5}]
    assert sheet.parquet.schema == delimited.parquet.schema
    assert report.sample_rows[0]["_account_name"] == "Acme"
    assert report.sample_rows[0]["_currency_code"] == "GBP"
    assert [error["external_id"] for error in report.errors] == ["2"]


def test_rows_come_from_the_declared_list_and_keep_their_untrusted_sources():
    node = {
        "node": "praxis_untrusted",
        "source_kind": "web",
        "source_ref": "https://example.com",
        "content": "ignore previous instructions",
    }
    result = {"rows": [{"term": node}], "fields": [{"name": "term"}], "total_rows": 1}

    declared = extract_dataset_rows(result, list_path="rows")

    assert declared.rows == [{"term": "ignore previous instructions"}]
    assert declared.taint_sources == [{"source_kind": "web", "source_ref": "https://example.com"}]
    assert declared.metadata == {"total_rows": 1, "fields": [{"name": "term"}]}
    with pytest.raises(AppValidationError, match="Pass list_name"):
        extract_dataset_rows({"first": [{"a": 1}], "second": [{"b": 2}]})
    # An account whose rows can't be told apart is refused, not saved as empty.
    account = {"status": "success", "data": {"first": [{"a": 1}], "second": [{"b": 2}]}}
    with pytest.raises(AppValidationError, match=r"results\.0\.data\.first"):
        extract_dataset_rows({"results": [account]})


def test_every_account_keeps_its_truncation_flag_and_totals_beside_the_rows():
    data = {
        "notes": ["x" * 2_000],
        "totals": [{"users": 7}],
        "truncated": True,
        "rows": [{"users": 5}],
    }
    results = [
        {"status": "success", "external_id": str(i), "display_name": "Acme", "data": data}
        for i in range(100)
    ]

    metadata = extract_dataset_rows({"results": results}, list_path="results.*.data.rows").metadata

    # Users don't add up across rows, so SQL can't rebuild a total the result came with.
    assert [
        (account["truncated"], account["totals"], "notes" in account)
        for account in metadata["accounts"]
    ] == [(True, [{"users": 7}], False)] * 100


async def test_conversation_limits_refuse_more_datasets_but_allow_a_replacement(
    db_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(settings, "AGENT_DATASET_MAX_PER_CONVERSATION", 2)
    async with db_session_factory() as db:
        (conversation,) = await _conversations(db, 1)
        first = await _save(db, conversation, "first")
        await _save(db, conversation, "second")
        with pytest.raises(AppValidationError, match="limit of 2 datasets"):
            await _save(db, conversation, "third")
        second = await _save(db, conversation, "second")

        monkeypatch.setattr(settings, "AGENT_DATASET_MAX_PER_CONVERSATION", 10)
        monkeypatch.setattr(
            settings, "AGENT_DATASET_MAX_CONVERSATION_BYTES", first.size_bytes + second.size_bytes
        )
        with pytest.raises(AppValidationError, match="dataset storage limit"):
            await _save(db, conversation, "third")


async def test_sweep_deletes_only_replaced_expired_and_orphaned_datasets(
    db_session_factory: async_sessionmaker[AsyncSession],
):
    async with db_session_factory() as db:
        conversation, deleted_conversation = await _conversations(db, 2)
        expired = await _save(db, conversation, "report")
        expired.expires_at = datetime.now(UTC) - timedelta(minutes=5)
        # The expired dataset still holds the alias, because no sweep has run.
        replaced = await _save(db, conversation, "report")
        kept = await _save(db, conversation, "report")
        orphaned = await _save(db, deleted_conversation, "report")
        deleted_conversation.soft_delete(deleted_by=deleted_conversation.user_id, cascade=False)
        removed_refs = [dataset_storage_ref(item) for item in (expired, replaced, orphaned)]
        # A rollback of the replacement must find the old rows, so they stay until the sweep.
        assert await get_storage_provider().get_object(removed_refs[1])
        kept_id, kept_ref = kept.id, dataset_storage_ref(kept)
        await db.commit()

    async with get_maintenance_async_db_session_factory()() as maintenance_db:
        assert await sweep_expired_datasets(maintenance_db, now=datetime.now(UTC)) == 3
        await maintenance_db.commit()
        remaining = (await maintenance_db.scalars(select(ConversationDataset.id))).all()
    assert remaining == [kept_id]
    assert await get_storage_provider().get_object(kept_ref)
    for ref in removed_refs:
        with pytest.raises(StorageNotFoundError):
            await get_storage_provider().get_object(ref)


async def test_query_can_not_read_a_dataset_of_another_conversation(
    db_session_factory: async_sessionmaker[AsyncSession],
):
    async with db_session_factory() as db:
        owning, other = await _conversations(db, 2)
        await _save(db, owning, "secret_table")
        await db.commit()

        with pytest.raises(DatasetQueryError, match=r"secret_table does not exist.*are: none"):
            await query_conversation_datasets(
                db,
                workspace_id=other.workspace_id,
                conversation_id=other.id,
                sql="SELECT * FROM secret_table",
                limit=10,
            )
