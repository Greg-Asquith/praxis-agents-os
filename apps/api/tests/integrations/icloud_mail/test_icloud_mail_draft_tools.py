# apps/api/tests/integrations/icloud_mail/test_icloud_mail_draft_tools.py

"""iCloud Mail drafts: saved in Drafts only, never sent, and replaced without losing others."""

from email import message_from_bytes, policy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from integrations.icloud_mail.client import ICloudMailClient
from integrations.icloud_mail.references import ICloudMailMessageReference
from integrations.icloud_mail.tools.create_draft import (
    DEFINITION as CREATE,
    icloud_mail_create_draft,
)
from integrations.icloud_mail.tools.edit_draft import DEFINITION as EDIT, icloud_mail_edit_draft
from services.integrations.context.domain import ResolvedActiveContext, ResolvedContextEntry
from tests.integrations.icloud_mail.support import (
    FakeFolder,
    FakeImapServer,
    FakeMessage,
    FakeSmtpServer,
    email_bytes,
)

ACCOUNT = "owner@icloud.com"
PASSWORD = "abcd-efgh-ijkl-mnop"
ORIGINAL = (
    b"From: Billing <billing@supplier.example>\r\n"
    b"Reply-To: replies@supplier.example\r\n"
    b"To: owner@icloud.com\r\n"
    b"Subject: Invoice 1042\r\n"
    b"Message-ID: <m1@supplier.example>\r\n"
    b"Content-Type: text/plain; charset=utf-8\r\n\r\n"
    b"Please confirm.\r\n"
)
SAVED_DRAFT = (
    b"From: owner@icloud.com\r\n"
    b"To: Kai <kai@example.com>\r\n"
    b"Bcc: lee@example.com\r\n"
    b"Subject: Quarterly plan\r\n"
    b"In-Reply-To: <m0@example.com>\r\n"
    b"References: <m0@example.com>\r\n"
    b"Content-Type: text/plain; charset=utf-8\r\n\r\n"
    b"First line\r\nsecond <line>\r\n"
)


def _reference(folder: str, uid: int) -> ICloudMailMessageReference:
    return ICloudMailMessageReference(
        mailbox_id=ACCOUNT, folder=folder, uidvalidity=7, uid=uid, label="iCloud Mail message"
    )


def _context(tool_name: str):
    mailbox = ResolvedContextEntry(
        integration_resource_id=uuid4(),
        provider_key="icloud_mail",
        resource_type="icloud_mailbox",
        external_id=ACCOUNT,
        display_name=ACCOUNT,
        connection_id=uuid4(),
        connection_label="iCloud Mail",
        connection_status="active",
        write_allowed=True,
        is_personal=True,
        permissions_metadata={"login_form": "name"},
    )
    return SimpleNamespace(
        deps=SimpleNamespace(
            active_context=ResolvedActiveContext(entries=(mailbox,)),
            db=object(),
            user=object(),
            workspace=SimpleNamespace(id=uuid4()),
            agent=SimpleNamespace(id=uuid4(), name="Mail agent"),
            run=SimpleNamespace(id=uuid4(), user_id=uuid4()),
        ),
        tool_name=tool_name,
        tool_call_id="call-1",
        tool_call_approved=True,
    )


@pytest.fixture
def apple(monkeypatch):
    """Fake iCloud IMAP and SMTP behind the real client, with the audit recorded."""
    apple = SimpleNamespace(
        imap=FakeImapServer(
            usernames={"owner"},
            password=PASSWORD,
            folders={
                "INBOX": FakeFolder(uidvalidity=7, messages={42: FakeMessage(ORIGINAL)}),
                "Drafts": FakeFolder(
                    uidvalidity=7,
                    messages={
                        3: FakeMessage(SAVED_DRAFT, {"\\Draft", "\\Seen"}),
                        # Another client marked this one deleted; removing a draft must leave it.
                        4: FakeMessage(SAVED_DRAFT, {"\\Draft", "\\Deleted"}),
                    },
                ),
            },
        ),
        smtp=FakeSmtpServer(password=PASSWORD),
        audit=AsyncMock(return_value=uuid4()),
    )
    client = AsyncMock(
        side_effect=lambda *_args, **_kwargs: ICloudMailClient(
            account=ACCOUNT,
            password=PASSWORD,
            open_imap=apple.imap.connect,
            open_smtp=apple.smtp.connect,
        )
    )
    for module in ("create_draft", "edit_draft"):
        monkeypatch.setattr(f"integrations.icloud_mail.tools.{module}.client_for_entry", client)
    monkeypatch.setattr(
        "services.integrations.operations.record_integration_operation_audit_event", apple.audit
    )
    return apple


def _drafts(apple) -> dict[int, FakeMessage]:
    return apple.imap.folders["Drafts"].messages


def _parsed(message: FakeMessage):
    return message_from_bytes(message.raw, policy=policy.default)


async def test_a_draft_is_saved_in_drafts_with_its_bcc_and_nothing_is_sent(apple):
    result = await icloud_mail_create_draft(
        _context("icloud_mail_create_draft"),
        to=["kai@example.com"],
        subject="Quarterly plan",
        body_html="<p>Numbers <b>attached</b>.</p><script>alert(1)</script>",
        bcc=["lee@example.com"],
    )

    saved = _drafts(apple)[5]
    draft = _parsed(saved)
    assert saved.flags == {"\\Draft", "\\Seen"}
    assert (draft["To"], draft["Bcc"], draft["Subject"]) == (
        "kai@example.com",
        "lee@example.com",
        "Quarterly plan",
    )
    assert "<script>" not in draft.get_body(("html",)).get_content()
    assert apple.smtp.commands == []
    assert not {"SELECT", "UID STORE", "UID EXPUNGE"} & set(apple.imap.commands)
    data = result["results"][0]["data"]
    assert (data["outcome"], data["draft"]["folder"], data["draft"]["uid"]) == (
        "applied",
        "Drafts",
        5,
    )
    pending = apple.audit.await_args_list[0].kwargs["operation_detail"].model_dump_json()
    assert all(value not in pending for value in ("Quarterly plan", "kai@", "lee@", "Numbers"))
    CREATE.output_model.model_validate(result)


async def test_a_reply_draft_takes_recipients_and_thread_from_the_original_left_unread(apple):
    args = {"reply_to": _reference("INBOX", 42), "body_html": "<p>Confirmed.</p>"}
    ctx = _context("icloud_mail_create_draft")

    display = await CREATE.approval_display_args(ctx.deps, args)
    await icloud_mail_create_draft(ctx, **args)

    assert (display["to"], display["subject"]) == (["replies@supplier.example"], "Re: Invoice 1042")
    draft = _parsed(_drafts(apple)[5])
    assert (draft["To"], draft["Subject"], draft["In-Reply-To"]) == (
        "replies@supplier.example",
        "Re: Invoice 1042",
        "<m1@supplier.example>",
    )
    assert apple.imap.folders["INBOX"].messages[42].flags == set()
    assert apple.smtp.commands == []


async def test_an_edit_keeps_what_it_was_not_given_and_removes_only_the_draft_it_replaces(apple):
    args = {"draft": _reference("Drafts", 3), "subject": "Quarterly plan v2"}
    ctx = _context("icloud_mail_edit_draft")

    display = await EDIT.approval_display_args(ctx.deps, args)
    result = await icloud_mail_edit_draft(ctx, **args)

    assert display["to"] == ["kai@example.com"]
    assert display["body_html"] == "<p>First line<br>second &lt;line&gt;</p>"
    assert sorted(_drafts(apple)) == [4, 5]
    draft = _parsed(_drafts(apple)[5])
    assert (draft["To"], draft["Bcc"], draft["Subject"], draft["In-Reply-To"]) == (
        "kai@example.com",
        "lee@example.com",
        "Quarterly plan v2",
        "<m0@example.com>",
    )
    assert "second <line>" in draft.get_body(("plain",)).get_content()
    assert set(apple.imap.folders["INBOX"].messages) == {42}
    assert result["results"][0]["data"]["draft"]["uid"] == 5
    EDIT.output_model.model_validate(result)


async def test_an_edit_refuses_a_message_outside_drafts_before_any_write(apple):
    result = await icloud_mail_edit_draft(
        _context("icloud_mail_edit_draft"), draft=_reference("INBOX", 42), subject="Changed"
    )

    assert result["results"][0]["error_code"] == "not_a_draft"
    assert not {"APPEND", "SELECT", "UID STORE", "UID EXPUNGE"} & set(apple.imap.commands)
    assert set(apple.imap.folders["INBOX"].messages) == {42}


async def test_an_edit_refuses_a_draft_whose_attachments_it_would_drop(apple):
    with_file = email_bytes(
        sender=ACCOUNT, to="kai@example.com", subject="Plan", body="Hi", html=""
    )
    _drafts(apple)[3] = FakeMessage(with_file, {"\\Draft"})

    result = await icloud_mail_edit_draft(
        _context("icloud_mail_edit_draft"), draft=_reference("Drafts", 3), subject="Changed"
    )

    assert result["results"][0]["error_code"] == "draft_has_attachments"
    assert "APPEND" not in apple.imap.commands and sorted(_drafts(apple)) == [3, 4]


async def test_only_a_lost_reply_after_the_save_started_is_unverified(apple):
    apple.imap.append_error = TimeoutError("timed out")
    args = {"to": ["kai@example.com"], "subject": "Plan", "body_html": "<p>Hi</p>"}

    lost = await icloud_mail_create_draft(_context("icloud_mail_create_draft"), **args)

    data = lost["results"][0]["data"]
    assert data["outcome"] == "unverified" and "Check Drafts" in data["detail"]
    assert str(apple.audit.await_args.kwargs["status"]) == "unverified"

    def unreachable():
        raise OSError("connection refused")

    apple.imap.connect = unreachable
    refused = await icloud_mail_create_draft(_context("icloud_mail_create_draft"), **args)

    data = refused["results"][0]["data"]
    assert (data["outcome"], data["error_code"]) == ("failed", "icloud_unavailable")
