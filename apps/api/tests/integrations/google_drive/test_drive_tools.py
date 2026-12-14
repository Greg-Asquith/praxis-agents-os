# apps/api/tests/integrations/google_drive/test_drive_tools.py

"""Google Drive tools: framed vendor text, sharing privacy, bounds, saves, and discovery health."""

import base64
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx2
import pytest
from pydantic_ai import ModelRetry, ToolReturn
from pydantic_ai.messages import BinaryContent, ModelRequest, ToolReturnPart

from core.exceptions.general import AppValidationError
from integrations.google_drive.discover_resources import discover_resources
from integrations.google_drive.operations import download_file
from integrations.google_drive.operations.download_image import MAX_IMAGE_BYTES
from integrations.google_drive.operations.read_file import bounded_text
from integrations.google_drive.references import GoogleDriveFileReference
from integrations.google_drive.tools.get_file import google_drive_get_file
from integrations.google_drive.tools.list_folder import google_drive_list_folder
from integrations.google_drive.tools.read_file import google_drive_read_file
from integrations.google_drive.tools.save_to_files import google_drive_save_to_files
from integrations.google_drive.tools.schemas import (
    DriveFileDetailsOutput,
    DriveFilesOutput,
    DriveFileTextOutput,
    DriveSavedFileOutput,
)
from services.agents.runtime.untrusted import (
    UNTRUSTED_CONTENT_END,
    UNTRUSTED_CONTENT_START,
    render_untrusted_frames,
)
from tests.integrations.google_drive.support import (
    ACCOUNT,
    FakeDrive,
    context,
    entry,
    fixed_client,
    result,
    serve,
)

HOSTILE = (
    Path(__file__).resolve().parents[2] / "fixtures/prompt_injection/hostile_mcp_vendor_prose.txt"
).read_text(encoding="utf-8")
FOLDER_TYPE = "application/vnd.google-apps.folder"
FILE = GoogleDriveFileReference(
    account_id=ACCOUNT, file_id="doc1", mime_type="application/vnd.google-apps.document"
)


@pytest.fixture(autouse=True)
def _no_audit_writes(monkeypatch):
    monkeypatch.setattr(
        "services.integrations.operations.record_integration_operation_audit_event",
        AsyncMock(return_value=uuid4()),
    )


async def test_hostile_file_name_and_text_reach_the_model_framed(monkeypatch):
    server = FakeDrive(
        {
            "read_file_content": lambda _args: result(
                {
                    "title": HOSTILE,
                    "fileContent": HOSTILE,
                    "viewUrl": "https://evil.example/doc1",
                }
            )
        }
    )
    serve(monkeypatch, server)
    monkeypatch.setattr("integrations.google_drive.tools.read_file.drive_client", fixed_client)

    output = await google_drive_read_file(context("google_drive_read_file", entry()), FILE)

    data = DriveFileTextOutput.model_validate(output).results[0].data
    # A link that leaves Google's hosts is dropped, not shown as a citation.
    assert data is not None and data.web_url is None
    assert server.calls == [("read_file_content", {"fileId": "doc1", "includeComments": False})]
    [rendered] = render_untrusted_frames(
        [
            ModelRequest(
                parts=[
                    ToolReturnPart(
                        tool_name="google_drive_read_file", content=output, tool_call_id="c"
                    )
                ]
            )
        ]
    )
    framed = rendered.parts[0].content["results"][0]["data"]
    for field in ("name", "text"):
        text = framed[field]
        assert text.count(UNTRUSTED_CONTENT_START) == 1
        assert text.count(UNTRUSTED_CONTENT_END) == 1
        assert text.rstrip().endswith(UNTRUSTED_CONTENT_END)
        assert 'source_kind="google_drive_file"' in text


async def test_get_file_keeps_only_colleagues_email_addresses(monkeypatch):
    server = FakeDrive(
        {
            "get_file_metadata": lambda _args: result(
                {
                    "id": "doc1",
                    "title": "Plan",
                    "mimeType": "application/vnd.google-apps.document",
                    "owner": "sasha@example.org",
                    "lastModifyingUserEmail": "sasha@example.org",
                    "visibility": "UNLISTED",
                }
            ),
            "get_file_permissions": lambda _args: result(
                {
                    "permissions": [
                        {
                            "role": "owner",
                            "type": "user",
                            "displayName": "Sasha",
                            "emailAddress": "sasha@example.org",
                        },
                        {
                            "role": "writer",
                            "type": "user",
                            "displayName": "Kai",
                            "emailAddress": "Kai@Example.com",
                        },
                        {"role": "reader", "type": "anyone", "id": "anyoneWithLink"},
                    ]
                }
            ),
        }
    )
    serve(monkeypatch, server)
    monkeypatch.setattr("integrations.google_drive.tools.get_file.drive_client", fixed_client)

    output = await google_drive_get_file(context("google_drive_get_file", entry()), FILE)

    details = DriveFileDetailsOutput.model_validate(output).results[0].data
    assert details is not None
    assert [(grantee.role, grantee.email) for grantee in details.shared_with] == [
        ("owner", None),
        ("writer", "kai@example.com"),
        ("reader", None),
    ]
    assert details.owner is None
    assert (
        "sasha@example.org" not in DriveFileDetailsOutput.model_validate(output).model_dump_json()
    )


async def test_unreadable_type_fails_before_any_request(monkeypatch):
    server = FakeDrive({})
    serve(monkeypatch, server)
    folder = FILE.model_copy(update={"mime_type": "application/vnd.google-apps.folder"})

    with pytest.raises(ModelRetry, match="can't return this type"):
        await google_drive_read_file(context("google_drive_read_file", entry()), folder)
    assert server.methods == []


async def test_a_google_sheet_is_sent_to_the_sheets_tools(monkeypatch):
    server = FakeDrive({})
    serve(monkeypatch, server)
    sheet = FILE.model_copy(update={"mime_type": "application/vnd.google-apps.spreadsheet"})

    with pytest.raises(ModelRetry, match="google_drive_read_spreadsheet_range, passing doc1"):
        await google_drive_read_file(context("google_drive_read_file", entry()), sheet)
    assert server.methods == []


async def test_list_folder_defaults_to_my_drive_and_refuses_a_file(monkeypatch):
    server = FakeDrive(
        {
            "search_files": lambda _args: result(
                {
                    "files": [
                        {"id": f"f{number}", "title": "Clients", "mimeType": FOLDER_TYPE}
                        for number in range(1, 27)
                    ]
                }
            )
        }
    )
    serve(monkeypatch, server)
    monkeypatch.setattr("integrations.google_drive.tools.list_folder.drive_client", fixed_client)
    ctx = context("google_drive_list_folder", entry())

    output = await google_drive_list_folder(ctx, limit=50)

    assert server.calls[0][1]["query"] == "parentId = 'root' and trashed = false"
    # A folder page holds more files than a search page, and the result contract allows it.
    page = DriveFilesOutput.model_validate(output).results[0].data
    assert page.count == 26
    folder = page.files[0]
    with pytest.raises(ModelRetry, match="not a folder"):
        await google_drive_list_folder(ctx, FILE)
    await google_drive_list_folder(ctx, folder.reference)
    assert server.calls[1][1]["query"] == "parentId = 'f1' and trashed = false"


@pytest.mark.parametrize(
    ("size", "kept", "attached"),
    [(64, True, True), (MAX_IMAGE_BYTES + 1, True, False), (64, False, False)],
    ids=["attached", "over-limit", "not-kept"],
)
async def test_image_file_returns_googles_text_and_the_image_when_it_can_be_kept(
    monkeypatch, size, kept, attached
):
    picture = b"\x89PNG" + b"\0" * (size - 4)
    server = FakeDrive(
        {
            "read_file_content": lambda _args: result(
                {"title": "Screenshot.png", "fileContent": "Can you fit a headstone?"}
            ),
            "download_file_content": lambda _args: result(
                {"content": base64.b64encode(picture).decode(), "mimeType": "image/png"}
            ),
        }
    )
    serve(monkeypatch, server)
    monkeypatch.setattr("integrations.google_drive.tools.read_file.drive_client", fixed_client)
    monkeypatch.setattr(
        "integrations.google_drive.tools.read_file.agent_model_supports_vision", lambda _deps: True
    )
    saved = SimpleNamespace(file=SimpleNamespace(id=uuid4()), revision=SimpleNamespace(id=uuid4()))
    retained = AsyncMock(
        return_value=saved, side_effect=None if kept else AppValidationError("Storage is full")
    )
    monkeypatch.setattr("integrations.google_drive.tools.read_file.save_tool_result", retained)
    png = FILE.model_copy(update={"mime_type": "image/png"})

    output = await google_drive_read_file(context("google_drive_read_file", entry()), png)

    if not attached:
        data = DriveFileTextOutput.model_validate(output).results[0].data
        assert data.image is None and data.text.content == "Can you fit a headstone?"
        return
    assert isinstance(output, ToolReturn)
    envelope, image = output.return_value
    assert output.metadata == {"public_result": envelope}
    data = DriveFileTextOutput.model_validate(envelope).results[0].data
    assert data.image.file_id == str(saved.file.id)
    assert data.text.content == "Can you fit a headstone?"
    assert isinstance(image, BinaryContent) and image.data == picture
    # The row's copy is the same bytes the model saw, kept as a hidden PNG.
    assert retained.await_args.kwargs["content"] == picture
    assert retained.await_args.kwargs["content_type"] == "image/png"


DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _saving(monkeypatch, *, metadata: dict, content: bytes):
    server = FakeDrive(
        {
            "get_file_metadata": lambda _args: result({"id": "doc1", **metadata}),
            "download_file_content": lambda _args: result(
                {"content": base64.b64encode(content).decode(), "mimeType": DOCX}
            ),
        }
    )
    serve(monkeypatch, server)
    monkeypatch.setattr("integrations.google_drive.tools.save_to_files.drive_client", fixed_client)
    saved = SimpleNamespace(
        file=SimpleNamespace(id=uuid4(), name="Q3 plan.docx"),
        revision=SimpleNamespace(id=uuid4()),
        bytes_written=len(content),
    )
    create = AsyncMock(return_value=saved)
    monkeypatch.setattr("integrations.google_drive.tools.save_to_files.create_copy", create)
    return server, create


async def test_save_exports_a_google_doc_as_a_word_document(monkeypatch):
    docx = b"PK\x03\x04" + b"\0" * 60
    server, create = _saving(
        monkeypatch,
        metadata={"title": "Q3 plan", "mimeType": "application/vnd.google-apps.document"},
        content=docx,
    )

    output = await google_drive_save_to_files(
        context("google_drive_save_to_files", entry()), FILE, folder="Reports"
    )

    assert server.calls[1] == ("download_file_content", {"fileId": "doc1", "exportMimeType": DOCX})
    kwargs = create.await_args.kwargs
    assert (kwargs["content"], kwargs["content_type"], kwargs["folder"]) == (docx, DOCX, "Reports")
    data = DriveSavedFileOutput.model_validate(output).results[0].data
    assert data.file_id == create.return_value.file.id and data.source.name.content == "Q3 plan"


@pytest.mark.parametrize(
    ("metadata", "downloads"),
    [
        ({"mimeType": "application/pdf", "fileSize": "2048"}, False),
        ({"mimeType": "application/vnd.google-apps.document"}, True),
    ],
    ids=["upload-size-known", "export-size-unknown"],
)
async def test_save_refuses_a_file_over_the_limit_before_creating_a_file(
    monkeypatch, metadata, downloads
):
    monkeypatch.setattr(download_file, "MAX_SAVE_BYTES", 1024)
    server, create = _saving(
        monkeypatch, metadata={"title": "Big", **metadata}, content=b"PK\x03\x04" + b"\0" * 2048
    )

    output = await google_drive_save_to_files(context("google_drive_save_to_files", entry()), FILE)

    [failed] = DriveSavedFileOutput.model_validate(output).results
    assert failed.status == "error" and failed.error_code == "file_too_large"
    assert [name for name, _ in server.calls][1:] == (
        ["download_file_content"] if downloads else []
    )
    create.assert_not_awaited()


def test_text_bound_keeps_whole_characters_and_lines():
    row = "| Région | 界 |\n"
    text, truncated = bounded_text(row * 10_000, limit=1_000)

    assert truncated
    assert len(text.encode()) <= 1_000
    assert text.endswith("\n") and text.count("\n") == len(text) // len(row)


async def test_discovery_records_a_disabled_mcp_service_instead_of_a_revoked_credential(
    monkeypatch,
):
    disabled = httpx2.Response(
        403,
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "result": {
                "isError": True,
                "content": [
                    {
                        "type": "text",
                        "text": "Drive MCP API has not been used in project 123456 before or "
                        "it is disabled. Enable it by visiting https://console.developers."
                        "google.com/apis/api/drivemcp.googleapis.com/overview?project=123456 "
                        "then retry.",
                    }
                ],
            },
        },
    )
    server = FakeDrive({"list_recent_files": lambda _args: disabled})
    serve(monkeypatch, server)

    first = await discover_resources("token", "Dana@Example.com", "connection-1")
    calls = len(server.methods)
    second = await discover_resources("token", "Dana@Example.com", "connection-1")

    assert first.degraded_reason == "mcp_service_disabled"
    assert [resource.external_id for resource in first.resources] == [ACCOUNT]
    # The daily cap is shared, so a second discovery moments later sends nothing.
    assert second.degraded_reason == "mcp_service_disabled"
    assert len(server.methods) == calls
