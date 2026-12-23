# apps/api/tests/services/datasets/test_compute_service_datasets.py

"""Dataset work through the compute service: what it may read and write, and its failures."""

from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.exceptions.general import AppValidationError
from core.settings import settings
from services.compute import run_compute_operation
from services.compute.domain import ComputeError, StoredInput, UploadTarget
from services.datasets.create_dataset import create_dataset
from services.datasets.query_datasets import query_conversation_datasets
from services.datasets.utils import new_dataset_ref
from services.datasets.worker import DatasetQueryError, DatasetWorkerBusyError, DatasetWorkerError
from services.media.utils import staging_ref
from services.storage.domain import StorageObjectRef
from services.storage.factory import get_storage_provider
from tests.support.compute import (
    FakeComputeService,
    run_compute_operation_module,
    signed_ref,
    use_fake_compute_service,
)
from tests.support.datasets import build_conversations, save_dataset_rows

pytestmark = pytest.mark.usefixtures("local_storage")


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> FakeComputeService:
    return use_fake_compute_service(monkeypatch)


def _stored_files(root: Path) -> list[Path]:
    # Local storage keeps each object's metadata in its own directory.
    return [
        path for path in root.rglob("*") if path.is_file() and path.suffix in {".parquet", ".bin"}
    ]


async def test_a_query_gives_the_service_only_the_conversations_own_tables(
    db_session_factory: async_sessionmaker[AsyncSession], service: FakeComputeService
):
    async with db_session_factory() as db:
        owning, other = await build_conversations(db, 2)
        await save_dataset_rows(db, owning, "secret_table")
        own = await save_dataset_rows(db, other, "own_table")

        async def query(sql: str):
            service.requests.clear()
            return await query_conversation_datasets(
                db,
                workspace_id=other.workspace_id,
                conversation_id=other.id,
                sql=sql,
                limit=10,
            )

        with pytest.raises(DatasetQueryError, match=r"secret_table does not exist.*: own_table"):
            await query("SELECT * FROM own_table JOIN secret_table USING (id)")
        assert [signed_ref(item["url"]).key for item in service.requests[0]["inputs"]] == [
            own.storage_key
        ]
        result = await query("SELECT value FROM own_table")

    assert result.rows == [{"value": "own_table"}]
    # The API passes references, never the table's bytes.
    assert service.requests[0]["arguments"]["data"] is None


async def test_a_load_that_fails_or_passes_a_limit_leaves_no_object(
    db_session_factory: async_sessionmaker[AsyncSession],
    service: FakeComputeService,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    async with db_session_factory() as db:
        (conversation,) = await build_conversations(db, 1)

        monkeypatch.setattr(settings, "AGENT_DATASET_MAX_CONVERSATION_BYTES", 10_000)
        first = await save_dataset_rows(db, conversation, "first")
        monkeypatch.setattr(
            settings, "AGENT_DATASET_MAX_CONVERSATION_BYTES", first.size_bytes * 2 - 1
        )
        with pytest.raises(AppValidationError, match="dataset storage limit"):
            await save_dataset_rows(db, conversation, "third")
        # A table that alone passes the limit is refused by the service, with the same reason.
        monkeypatch.setattr(settings, "AGENT_DATASET_MAX_CONVERSATION_BYTES", first.size_bytes - 1)
        with pytest.raises(AppValidationError, match="dataset storage limit"):
            await save_dataset_rows(db, conversation, "fourth")
        assert len(_stored_files(tmp_path)) == 1
        monkeypatch.setattr(settings, "AGENT_DATASET_MAX_CONVERSATION_BYTES", 10_000)

        async def post_with(change):
            async def post(*args, **kwargs):
                return change(await FakeComputeService.post(service, *args, **kwargs))

            monkeypatch.setattr(run_compute_operation_module, "post_isolated_operation", post)
            await save_dataset_rows(db, conversation, "first")

        def lose_connection(_body):
            raise ComputeError("busy", "The compute service is busy.")

        def corrupt(body):
            body["result"]["value"]["row_count"] = "many"
            return body

        # The service stored the table, but its answer was lost or can't be read.
        with pytest.raises(DatasetWorkerBusyError):
            await post_with(lose_connection)
        with pytest.raises(DatasetWorkerError, match="invalid result"):
            await post_with(corrupt)
        assert [path.stem for path in _stored_files(tmp_path)] == [str(first.id)]


async def test_rows_over_the_inline_limit_travel_through_staging_that_is_deleted(
    db_session_factory: async_sessionmaker[AsyncSession],
    service: FakeComputeService,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    monkeypatch.setattr(run_compute_operation_module, "MAX_INLINE_BYTES", 100)
    async with db_session_factory() as db:
        (conversation,) = await build_conversations(db, 1)
        created = await create_dataset(
            db,
            workspace_id=conversation.workspace_id,
            conversation_id=conversation.id,
            run_id=None,
            tool_call_id=None,
            tool_name="save_dataset",
            rows=[{"id": index} for index in range(100)],
        )

    (request,) = service.requests
    staged = signed_ref(request["inputs"][0]["url"])
    assert request["arguments"]["data"] is None
    assert staged.key.startswith(f"platform/media-staging/{conversation.workspace_id}/")
    assert created.dataset.row_count == 100
    assert [path.stem for path in _stored_files(tmp_path)] == [str(created.dataset.id)]


async def test_another_workspaces_objects_are_never_signed(service: FakeComputeService):
    workspace_id = uuid4()

    def table(owner) -> StorageObjectRef:
        return new_dataset_ref(owner, uuid4(), uuid4())

    async def run(source: StorageObjectRef, target: StorageObjectRef) -> None:
        await run_compute_operation(
            "dataset.ingest_file",
            workspace_id=workspace_id,
            args={"format": "csv"},
            payload=[StoredInput(source, 10)],
            output=UploadTarget(target, "application/octet-stream", 100),
            timeout_seconds=30,
        )

    foreign_target = table(uuid4())
    await get_storage_provider().put_object(foreign_target, b"theirs")
    for source, target in (
        (table(uuid4()), table(workspace_id)),
        (staging_ref(uuid4(), uuid4(), 0, ".bin"), table(workspace_id)),
        (table(workspace_id), foreign_target),
    ):
        with pytest.raises(ComputeError) as error:
            await run(source, target)
        assert error.value.code == "forbidden"

    assert service.requests == []
    # A refusal must not clean up an object the call never owned.
    assert await get_storage_provider().get_object(foreign_target) == b"theirs"
