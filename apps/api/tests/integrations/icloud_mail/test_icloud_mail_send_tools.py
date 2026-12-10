# apps/api/tests/integrations/icloud_mail/test_icloud_mail_send_tools.py

"""iCloud Mail sends and replies: approval, the SMTP envelope, outcomes, and threading."""

from email import message_from_bytes, policy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic_ai import ModelRetry
from sqlalchemy.ext.asyncio import AsyncSession

from integrations.icloud_mail.client import ICloudMailClient
from integrations.icloud_mail.operations.send_message import Original, reply_recipients
from integrations.icloud_mail.references import ICloudMailMessageReference
from integrations.icloud_mail.tools.reply_to_message import (
    icloud_mail_reply_to_message,
    reply_display_args,
)
from integrations.icloud_mail.tools.send_message import DEFINITION as SEND, icloud_mail_send_message
from integrations.icloud_mail.tools.writes import outgoing_message_id
from models.email_suppression import WorkspaceEmailSuppression
from services.integrations.context.domain import ResolvedActiveContext, ResolvedContextEntry
from tests.factories import build_workspace
from tests.integrations.icloud_mail.support import (
    FakeFolder,
    FakeImapServer,
    FakeMessage,
    FakeSmtpServer,
)

ACCOUNT = "owner@icloud.com"
PASSWORD = "abcd-efgh-ijkl-mnop"
# A message to the account and Kai, from a supplier whose replies go to another address.
ORIGINAL = (
    b"From: Billing <billing@supplier.example>\r\n"
    b"Reply-To: replies@supplier.example\r\n"
    b"To: owner@icloud.com, Kai <kai@example.com>\r\n"
    b"Cc: dana@example.com\r\n"
    b"Subject: Invoice 1042\r\n"
    b"Message-ID: <m1@supplier.example>\r\n"
    b"References: <r0@supplier.example>\r\n"
    b"Content-Type: text/plain; charset=utf-8\r\n\r\n"
    b"Please confirm.\r\n"
)
SEND_ARGS = {
    "to": ["kai@example.com"],
    "subject": "Quarterly plan",
    "body_html": "<p>Draft <b>attached</b>.</p><script>alert(1)</script>",
    "cc": ["dana@example.com"],
    "bcc": ["lee@example.com"],
}
REFERENCE = ICloudMailMessageReference(
    mailbox_id=ACCOUNT, folder="INBOX", uidvalidity=7, uid=42, label="iCloud Mail message"
)


def _mailbox(*, writable: bool = True) -> ResolvedContextEntry:
    return ResolvedContextEntry(
        integration_resource_id=uuid4(),
        provider_key="icloud_mail",
        resource_type="icloud_mailbox",
        external_id=ACCOUNT,
        display_name=ACCOUNT,
        connection_id=uuid4(),
        connection_label="iCloud Mail",
        connection_status="active",
        write_allowed=writable,
        is_personal=True,
        permissions_metadata={"login_form": "name"},
    )


def _context(tool_name: str, *, writable: bool = True, db=None, workspace=None):
    return SimpleNamespace(
        deps=SimpleNamespace(
            active_context=ResolvedActiveContext(entries=(_mailbox(writable=writable),)),
            db=db or object(),
            user=object(),
            workspace=workspace or SimpleNamespace(id=uuid4()),
            agent=SimpleNamespace(id=uuid4(), name="Mail agent"),
            run=SimpleNamespace(id=uuid4(), user_id=uuid4()),
        ),
        tool_name=tool_name,
        tool_call_id="call-1",
        tool_call_approved=True,
    )


@pytest.fixture
def apple(monkeypatch):
    """Fake iCloud IMAP and SMTP behind the real client, with audit and Do Not Email recorded."""
    apple = SimpleNamespace(
        imap=FakeImapServer(
            usernames={"owner"},
            password=PASSWORD,
            folders={
                "INBOX": FakeFolder(uidvalidity=7, messages={42: FakeMessage(ORIGINAL)}),
                "Sent Messages": FakeFolder(uidvalidity=7, flags="\\HasNoChildren \\Sent"),
            },
        ),
        smtp=FakeSmtpServer(password=PASSWORD),
        on_rejected=AsyncMock(),
        audit=AsyncMock(return_value=uuid4()),
    )
    client = AsyncMock(
        side_effect=lambda *_args, **_kwargs: ICloudMailClient(
            account=ACCOUNT,
            password=PASSWORD,
            open_imap=apple.imap.connect,
            open_smtp=apple.smtp.connect,
            on_rejected=apple.on_rejected,
        )
    )
    for module in ("send_message", "reply_to_message"):
        monkeypatch.setattr(f"integrations.icloud_mail.tools.{module}.client_for_entry", client)
    monkeypatch.setattr(
        "services.integrations.operations.record_integration_operation_audit_event", apple.audit
    )
    return apple


@pytest.fixture
def no_listed_recipients(monkeypatch):
    monkeypatch.setattr(
        "integrations.icloud_mail.tools.writes.refuse_suppressed_recipients", AsyncMock()
    )
    for module in ("send_message", "reply_to_message"):
        monkeypatch.setattr(
            f"integrations.icloud_mail.tools.{module}.flag_suppressed_recipients",
            AsyncMock(side_effect=lambda _db, *, workspace_id, display_args: display_args),
        )


async def _approve_reply(monkeypatch, ctx, **args):
    """Records the display the approver saw, as the approval runtime does."""
    display = await reply_display_args(ctx.deps, {"message": REFERENCE, **args})
    monkeypatch.setattr(
        "integrations.icloud_mail.tools.reply_to_message.approved_display_args",
        lambda _ctx: display,
    )
    return display


def _sent(apple):
    [raw] = apple.smtp.messages
    return message_from_bytes(raw, policy=policy.default)


@pytest.mark.usefixtures("no_listed_recipients")
async def test_a_send_goes_over_starttls_with_bcc_only_in_the_envelope(apple):
    result = await icloud_mail_send_message(_context("icloud_mail_send_message"), **SEND_ARGS)

    assert apple.smtp.commands[:2] == ["STARTTLS", f"AUTH {ACCOUNT}"]
    assert apple.smtp.envelope == ["kai@example.com", "dana@example.com", "lee@example.com"]
    sent = _sent(apple)
    assert (sent["From"], sent["To"], sent["Cc"], sent["Bcc"]) == (
        ACCOUNT,
        "kai@example.com",
        "dana@example.com",
        None,
    )
    assert "<script>" not in sent.get_body(("html",)).get_content()
    assert sent.get_body(("plain",)).get_content().strip() == "Draft attached."
    data = result["results"][0]["data"]
    assert (data["outcome"], data["message_id"]) == ("applied", sent["Message-ID"])
    assert sent["Message-ID"].endswith("@icloud.com>")
    # Apple's SMTP keeps no copy, so one is filed in Sent Messages, read and with its Bcc.
    [copy] = apple.imap.folders["Sent Messages"].messages.values()
    filed = message_from_bytes(copy.raw, policy=policy.default)
    assert (copy.flags, filed["Bcc"], filed["Message-ID"]) == (
        {"\\Seen"},
        "lee@example.com",
        sent["Message-ID"],
    )
    pending = apple.audit.await_args_list[0].kwargs["operation_detail"].model_dump_json()
    assert all(value not in pending for value in ("Quarterly plan", "kai@", "lee@", "Draft"))
    SEND.output_model.model_validate(result)


@pytest.mark.usefixtures("no_listed_recipients")
async def test_a_sent_copy_is_filed_once_and_its_failure_does_not_fail_the_send(apple):
    ctx = _context("icloud_mail_send_message")
    sent_folder = apple.imap.folders["Sent Messages"]
    already = outgoing_message_id(ctx, ACCOUNT)
    sent_folder.messages[1] = FakeMessage(f"Message-ID: {already}\r\n\r\nHi\r\n".encode())

    filed = await icloud_mail_send_message(ctx, **SEND_ARGS)

    assert list(sent_folder.messages) == [1] and filed["results"][0]["data"]["detail"] is None

    del apple.imap.folders["Sent Messages"]
    result = await icloud_mail_send_message(_context("icloud_mail_send_message"), **SEND_ARGS)

    data = result["results"][0]["data"]
    assert data["outcome"] == "applied" and "Sent Messages" in data["detail"]
    assert len(apple.smtp.messages) == 2


@pytest.mark.usefixtures("no_listed_recipients")
async def test_a_refused_recipient_sends_to_nobody(apple):
    apple.smtp.refuse = frozenset({"dana@example.com"})

    result = await icloud_mail_send_message(_context("icloud_mail_send_message"), **SEND_ARGS)

    data = result["results"][0]["data"]
    assert (data["outcome"], data["error_code"]) == ("failed", "recipient_refused")
    assert "DATA" not in apple.smtp.commands and "RSET" in apple.smtp.commands


@pytest.mark.usefixtures("no_listed_recipients")
async def test_a_message_apple_refuses_after_the_data_is_failed_and_not_filed(apple):
    apple.smtp.data_reply = (554, b"5.7.1 message refused")

    result = await icloud_mail_send_message(_context("icloud_mail_send_message"), **SEND_ARGS)

    data = result["results"][0]["data"]
    assert (data["outcome"], data["error_code"]) == ("failed", "send_refused")
    assert not apple.imap.folders["Sent Messages"].messages


@pytest.mark.usefixtures("no_listed_recipients")
async def test_only_a_lost_reply_after_the_data_is_unverified(apple):
    apple.smtp.data_error = TimeoutError("timed out")

    lost = await icloud_mail_send_message(_context("icloud_mail_send_message"), **SEND_ARGS)

    assert len(apple.smtp.messages) == 1
    assert lost["results"][0]["data"]["outcome"] == "unverified"
    assert str(apple.audit.await_args.kwargs["status"]) == "unverified"

    def unreachable():
        raise OSError("connection refused")

    apple.smtp.connect = unreachable
    refused = await icloud_mail_send_message(_context("icloud_mail_send_message"), **SEND_ARGS)

    data = refused["results"][0]["data"]
    assert (data["outcome"], data["error_code"]) == ("failed", "icloud_unavailable")
    assert len(apple.smtp.messages) == 1


@pytest.mark.usefixtures("no_listed_recipients")
async def test_a_refused_password_on_send_asks_to_reconnect(apple):
    apple.smtp.password = "revoked"

    result = await icloud_mail_send_message(_context("icloud_mail_send_message"), **SEND_ARGS)

    data = result["results"][0]["data"]
    assert (data["outcome"], data["error_code"]) == ("failed", "reconnect_required")
    apple.on_rejected.assert_awaited_once()
    assert apple.smtp.messages == []


@pytest.mark.usefixtures("no_listed_recipients")
async def test_a_reply_goes_to_reply_to_in_the_same_thread_and_leaves_the_original_unread(
    apple, monkeypatch
):
    ctx = _context("icloud_mail_reply_to_message")
    display = await _approve_reply(monkeypatch, ctx, body_html="<p>Confirmed.</p>", reply_all=False)
    assert (display["to"], display["cc"], display["subject"]) == (
        ["replies@supplier.example"],
        [],
        "Re: Invoice 1042",
    )

    await icloud_mail_reply_to_message(
        ctx, message=REFERENCE, body_html="<p>Confirmed.</p>", reply_all=False
    )

    sent = _sent(apple)
    assert apple.smtp.envelope == ["replies@supplier.example"]
    assert (sent["Subject"], sent["In-Reply-To"], sent["References"]) == (
        "Re: Invoice 1042",
        "<m1@supplier.example>",
        "<r0@supplier.example> <m1@supplier.example>",
    )
    assert apple.imap.folders["INBOX"].messages[42].flags == set()
    assert "SELECT" not in apple.imap.commands and "UID STORE" not in apple.imap.commands


@pytest.mark.usefixtures("no_listed_recipients")
async def test_reply_all_sends_to_the_recipients_the_approver_saw(apple, monkeypatch):
    ctx = _context("icloud_mail_reply_to_message")
    display = await _approve_reply(monkeypatch, ctx, body_html="<p>Thanks.</p>", reply_all=True)
    assert display["cc"] == ["kai@example.com", "dana@example.com"]

    await icloud_mail_reply_to_message(
        ctx, message=REFERENCE, body_html="<p>Thanks.</p>", reply_all=True, cc=["kai@example.com"]
    )

    # The approver took Dana off the card; the account itself is never copied.
    assert apple.smtp.envelope == ["replies@supplier.example", "kai@example.com"]


async def test_a_reply_without_approved_details_performs_no_provider_io(apple):
    ctx = _context("icloud_mail_reply_to_message")
    ctx.tool_call_approved = False

    with pytest.raises(ModelRetry, match="approved details are unavailable"):
        await icloud_mail_reply_to_message(
            ctx, message=REFERENCE, body_html="<p>Hi</p>", reply_all=False
        )

    assert apple.imap.commands == [] and apple.smtp.commands == []
    apple.audit.assert_not_awaited()


async def test_a_mailbox_connected_before_sends_is_asked_to_refresh_before_any_request(apple):
    ctx = _context("icloud_mail_send_message", writable=False)

    with pytest.raises(ModelRetry, match="Refresh it in Integrations"):
        SEND.args_validator(ctx, **SEND_ARGS)

    assert apple.smtp.commands == []


def test_reply_recipients_leave_out_the_account_and_answer_your_own_sent_mail():
    sent_by_you = Original(
        reply_to=[],
        sender=["Owner@iCloud.com"],
        to=["kai@example.com"],
        cc=[ACCOUNT, "dana@example.com"],
        subject="Plan",
        message_id=None,
        references=[],
    )

    assert reply_recipients(sent_by_you, ACCOUNT, reply_all=True) == (
        ["kai@example.com"],
        ["dana@example.com"],
    )


async def test_a_reply_to_a_listed_sender_sends_nothing(
    apple, monkeypatch, db_session: AsyncSession
):
    workspace = build_workspace(slug=f"icloud-guard-{uuid4().hex[:8]}")
    db_session.add(workspace)
    await db_session.flush()
    db_session.add(
        WorkspaceEmailSuppression(
            workspace_id=workspace.id,
            email="replies@supplier.example",
            match_key="replies@supplier.example",
            reason="Asked not to be emailed",
        )
    )
    await db_session.flush()
    ctx = _context("icloud_mail_reply_to_message", db=db_session, workspace=workspace)
    display = await _approve_reply(monkeypatch, ctx, body_html="<p>Confirmed.</p>", reply_all=False)
    assert display["_do_not_email"]

    result = await icloud_mail_reply_to_message(
        ctx, message=REFERENCE, body_html="<p>Confirmed.</p>", reply_all=False
    )

    data = result["results"][0]["data"]
    assert (data["outcome"], data["error_code"]) == ("failed", "do_not_email")
    assert apple.smtp.commands == []


@pytest.mark.usefixtures("no_listed_recipients")
async def test_a_reply_whose_reply_all_differs_from_the_one_shown_sends_nothing(apple, monkeypatch):
    ctx = _context("icloud_mail_reply_to_message")
    await _approve_reply(monkeypatch, ctx, body_html="<p>Thanks.</p>", reply_all=False)

    with pytest.raises(ModelRetry, match="Prepare the reply again"):
        await icloud_mail_reply_to_message(
            ctx, message=REFERENCE, body_html="<p>Thanks.</p>", reply_all=True, cc=[]
        )
    assert apple.smtp.commands == []
