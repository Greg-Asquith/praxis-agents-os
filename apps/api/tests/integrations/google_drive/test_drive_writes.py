# apps/api/tests/integrations/google_drive/test_drive_writes.py

"""Google Drive creates and copies: arguments sent, lost replies, grants, and confirmations."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx2
import pytest
from pydantic_ai import ApprovalRequired, ModelRetry

from integrations.google_drive.references import GoogleDriveFileReference
from integrations.google_drive.tools import create_file as create_module
from integrations.google_drive.tools.create_file import google_drive_create_file
from integrations.google_drive.tools.schemas import DriveWriteOutput
from services.agents.vendor_confirmation import (
    VENDOR_CONFIRMATION_ANSWER_KEY,
    VENDOR_CONFIRMATION_STATE_KEY,
    VendorConfirmationAnswer,
    VendorConfirmationState,
)
from services.audit_events import AuditStatus
from services.integrations.files import FileReference
from tests.integrations.google_drive.support import (
    ACCOUNT,
    FakeDrive,
    context,
    entry,
    fixed_client,
    result,
    serve,
)

FOLDER = GoogleDriveFileReference(
    account_id=ACCOUNT, file_id="folder1", mime_type="application/vnd.google-apps.folder"
)
CREATED = {
    "id": "doc2",
    "title": "Q4 plan",
    "mimeType": "application/vnd.google-apps.document",
    "viewUrl": "https://docs.google.com/document/d/doc2/edit",
}
# Google's form for a write it wants confirmed, as recorded for `trash_file`.
CONFIRMATION = {
    "resultType": "input_required",
    "requestState": "opaque-state",
    "inputRequests": {
        "approval_choice": {
            "method": "elicitation/create",
            "params": {
                "mode": "form",
                "message": 'You\'re about to create **"Q4 plan"**.',
                "requestedSchema": {
                    "type": "object",
                    "properties": {
                        "approval_choice": {
                            "type": "string",
                            "oneOf": [
                                {"const": "ALLOW_ONCE", "title": "Allow once"},
                                {"const": "DENY_ONCE", "title": "Don't allow"},
                            ],
                        }
                    },
                },
            },
        }
    },
}


@pytest.fixture(autouse=True)
def audit_events(monkeypatch):
    record = AsyncMock(return_value=uuid4())
    monkeypatch.setattr(
        "services.integrations.operations.record_integration_operation_audit_event", record
    )
    monkeypatch.setattr("integrations.google_drive.tools.writes.drive_client", fixed_client)
    return record


def _ctx():
    return context("google_drive_create_file", entry(write_allowed=True))


async def test_create_makes_a_doc_in_the_chosen_folder_with_current_arguments(monkeypatch):
    server = FakeDrive({"create_file": lambda _args: result(CREATED)})
    serve(monkeypatch, server)

    output = await google_drive_create_file(
        _ctx(), "  Q4   plan ", "document", folder=FOLDER, text="Revenue grew."
    )

    assert server.calls == [
        (
            "create_file",
            {
                "title": "Q4 plan",
                "parentId": "folder1",
                "textContent": "Revenue grew.",
                "contentMimeType": "text/plain",
            },
        )
    ]
    data = DriveWriteOutput.model_validate(output).results[0].data
    assert data.outcome == "applied"
    assert data.file.reference.file_id == "doc2"


async def test_lost_create_reply_is_unverified_lists_matches_and_is_not_retried(monkeypatch):
    def lost(_args):
        raise httpx2.ReadTimeout("reply lost")

    match = {**CREATED, "id": "doc3"}
    server = FakeDrive(
        {"create_file": lost, "search_files": lambda _args: result({"files": [match]})}
    )
    serve(monkeypatch, server)

    output = await google_drive_create_file(_ctx(), "Q4 plan", "spreadsheet")

    assert [name for name, _ in server.calls] == ["create_file", "search_files"]
    query = server.calls[1][1]["query"]
    assert "title = 'Q4 plan'" in query and "parentId = 'root'" in query
    entry_result = DriveWriteOutput.model_validate(output).results[0]
    assert entry_result.error_code == "unverified_mutation"
    assert entry_result.data.outcome == "unverified"
    assert [item.reference.file_id for item in entry_result.data.candidates] == ["doc3"]


async def test_write_without_the_drive_file_grant_fails_before_any_request(monkeypatch):
    server = FakeDrive({})
    serve(monkeypatch, server)

    with pytest.raises(ModelRetry, match="reconnect Google Drive"):
        await google_drive_create_file(
            context("google_drive_create_file", entry(write_allowed=False)), "Q4 plan", "folder"
        )
    assert server.methods == []


async def test_google_confirmation_suspends_the_run_with_the_sent_arguments(
    monkeypatch, audit_events
):
    server = FakeDrive({"create_file": lambda _args: CONFIRMATION})
    serve(monkeypatch, server)

    with pytest.raises(ApprovalRequired) as raised:
        await google_drive_create_file(_ctx(), "Q4 plan", "presentation")

    state = raised.value.metadata[VENDOR_CONFIRMATION_STATE_KEY]
    assert state["arguments"] == {
        "title": "Q4 plan",
        "contentMimeType": "application/vnd.google-apps.presentation",
    }
    # Google ran nothing, so the attempt is recorded as skipped, not as a failure.
    closed = audit_events.await_args_list[-1].kwargs
    assert closed["status"] == AuditStatus.SUCCESS
    assert closed["operation_detail"].intent_counts.skipped == 1


async def test_upload_confirmation_saves_a_digest_and_the_answer_sends_the_pinned_file(
    monkeypatch,
):
    replies = iter([CONFIRMATION, result(CREATED)])
    server = FakeDrive({"create_file": lambda _args: next(replies)})
    serve(monkeypatch, server)
    file = SimpleNamespace(id=uuid4(), name="a.pdf")
    revision = SimpleNamespace(
        id=uuid4(), size_bytes=4, content_type="application/pdf", content_hash="hash"
    )
    monkeypatch.setattr(
        create_module, "resolve_workspace_file_source", AsyncMock(return_value=(file, revision))
    )
    monkeypatch.setattr(create_module, "read_pinned_file_source", AsyncMock(return_value=b"%PDF"))
    pins = {"_files": [create_module._file_details(file, revision)]}
    monkeypatch.setattr(create_module, "approved_display_args", lambda _ctx: pins)
    source = FileReference(entity_id=file.id, label="Contract")
    ctx = _ctx()

    with pytest.raises(ApprovalRequired) as raised:
        await google_drive_create_file(ctx, "Contract", "upload", source=source)

    saved = raised.value.metadata[VENDOR_CONFIRMATION_STATE_KEY]
    assert saved["arguments"]["base64Content"].startswith("sha256:")
    answer = VendorConfirmationAnswer(
        state=VendorConfirmationState.model_validate(saved), choice="ALLOW_ONCE"
    )
    ctx.tool_call_approved = True
    ctx.tool_call_metadata = {VENDOR_CONFIRMATION_ANSWER_KEY: answer.model_dump(mode="json")}

    # Content other than what Google asked about is never sent on the saved answer.
    monkeypatch.setattr(create_module, "read_pinned_file_source", AsyncMock(return_value=b"else"))
    changed = await google_drive_create_file(ctx, "Contract", "upload", source=source)
    refused = DriveWriteOutput.model_validate(changed).results[0].data
    assert (refused.outcome, refused.error_code) == ("failed", "vendor_confirmation_stale")
    assert len(server.calls) == 1

    monkeypatch.setattr(create_module, "read_pinned_file_source", AsyncMock(return_value=b"%PDF"))
    output = await google_drive_create_file(ctx, "Contract", "upload", source=source)

    assert server.calls[1][1]["base64Content"] == "JVBERg=="
    data = DriveWriteOutput.model_validate(output).results[0].data
    assert (data.outcome, data.confirmed_with) == ("applied", "Allow once")
