# apps/api/tests/services/documents/test_compute_service_documents.py

"""Document work through the compute service: what travels where, and its failures."""

from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from docx import Document

from services.compute.domain import ComputeError, StoredInput
from services.documents.runner import run_document_operation
from services.documents.worker import DocumentRejectedError, DocumentWorkerError
from services.storage.domain import StorageBucket, make_storage_object_ref
from services.storage.factory import get_storage_provider
from tests.support.compute import (
    FakeComputeService,
    run_compute_operation_module,
    signed_ref,
    use_fake_compute_service,
)
from tests.support.documents import tiny_docx
from tests.support.office_documents import PNG_PIXEL, memo_document
from utils.document_markdown import DocumentConversionError, convert_document_to_markdown

pytestmark = pytest.mark.usefixtures("local_storage")

_READ_ARGS = {"max_chars": 60_000, "source_ref": "file:f/revision:r"}


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> FakeComputeService:
    return use_fake_compute_service(monkeypatch)


async def _stored_document(workspace_id: UUID, content: bytes) -> StoredInput:
    ref = make_storage_object_ref(
        StorageBucket.PRIVATE, f"workspaces/{workspace_id}/files/{uuid4()}.docx"
    )
    await get_storage_provider().put_object(ref, content)
    return StoredInput(ref, len(content))


def _staged_files(root: Path) -> list[Path]:
    return [path for path in root.rglob("media-staging/**/*") if path.is_file()]


async def test_an_edit_signs_the_file_and_leaves_nothing_in_staging(
    service: FakeComputeService, tmp_path: Path
):
    workspace_id = uuid4()
    source = await _stored_document(workspace_id, memo_document())

    edited = await run_document_operation(
        "edit",
        document_format="docx",
        source=source,
        workspace_id=workspace_id,
        args={
            **_READ_ARGS,
            "author": "Agent",
            "max_cells": 1_000,
            "operations": [
                {"op": "insert_paragraphs", "paragraphs": ["Added"]},
                {"op": "add_image", "image": 0, "width": 20},
            ],
        },
        attachments=[PNG_PIXEL],
    )
    read = await run_document_operation(
        "read", document_format="docx", source=edited.data, args=_READ_ARGS
    )

    document = Document(BytesIO(edited.data))
    assert "Added" in [paragraph.text for paragraph in document.paragraphs]
    assert len(document.inline_shapes) == 1
    assert "Added" in str(read.value)
    edit_request, read_request = service.requests
    file_url, image_url = (item["url"] for item in edit_request["inputs"])
    assert signed_ref(file_url) == source.ref
    assert signed_ref(image_url).key.startswith(f"platform/media-staging/{workspace_id}/")
    # A small document the API already holds travels in the request.
    assert read_request["inputs"] == [] and read_request["arguments"]["data"]
    assert _staged_files(tmp_path) == []


async def test_conversion_failures_keep_their_codes(
    service: FakeComputeService, monkeypatch: pytest.MonkeyPatch
):
    async def convert(content: bytes) -> str:
        return await convert_document_to_markdown(
            content, content_type="application/octet-stream", filename="r.docx", max_bytes=1_000
        )

    assert "Quarterly Results" in await convert(tiny_docx())
    with pytest.raises(DocumentConversionError) as unreadable:
        await convert(b"PK not a document")
    assert unreadable.value.code == "unreadable"

    # An extraction job ends for good on too_large, and tries again later on the others.
    for service_code, code in {
        "unavailable": "unavailable",
        "transfer_failed": "unavailable",
        "busy": "busy",
        "timeout": "timeout",
        "resource_limit": "too_large",
    }.items():

        async def fail(*_args, service_code=service_code, **_kwargs):
            raise ComputeError(service_code, "")

        monkeypatch.setattr(run_compute_operation_module, "post_isolated_operation", fail)
        with pytest.raises(DocumentConversionError) as failed:
            await convert(tiny_docx())
        assert failed.value.code == code


async def test_another_workspaces_document_is_never_read(
    service: FakeComputeService, monkeypatch: pytest.MonkeyPatch
):
    source = await _stored_document(uuid4(), memo_document())

    async def read(workspace_id: UUID | None):
        await run_document_operation(
            "read",
            document_format="docx",
            source=source,
            workspace_id=workspace_id,
            args=_READ_ARGS,
        )

    for workspace_id in (uuid4(), None):
        with pytest.raises(DocumentWorkerError):
            await read(workspace_id)
    assert service.requests == []

    # The rule holds without the service too.
    monkeypatch.setattr("services.documents.runner.settings.COMPUTE_URL", None)
    with pytest.raises(DocumentWorkerError):
        await read(uuid4())


async def test_a_document_over_the_size_limit_is_refused_before_it_is_signed(
    service: FakeComputeService, monkeypatch: pytest.MonkeyPatch
):
    workspace_id = uuid4()
    source = await _stored_document(workspace_id, memo_document())
    monkeypatch.setattr("services.documents.runner.settings.DOCUMENT_TOOLS_MAX_SOURCE_BYTES", 100)

    with pytest.raises(DocumentRejectedError, match="larger than"):
        await run_document_operation(
            "read",
            document_format="docx",
            source=source,
            workspace_id=workspace_id,
            args=_READ_ARGS,
        )
    assert service.requests == []
