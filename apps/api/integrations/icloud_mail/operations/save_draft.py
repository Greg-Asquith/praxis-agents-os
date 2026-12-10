# apps/api/integrations/icloud_mail/operations/save_draft.py

"""Read a saved iCloud Mail draft and save a new or replacement draft in Drafts."""

from datetime import datetime
from email.message import EmailMessage
from html import escape

from core.exceptions.integration import IntegrationFailureDisposition, IntegrationValidationError

from ..client import PROVIDER_KEY, DraftsSession, ICloudMailClient, ImapSession
from ..folders import decode_folder_name, folder_wire_name
from .read_message import fetch_message, message_bodies
from .send_message import MESSAGE_ID, OutgoingMail, plain_addresses
from .utils import header_text, message_moved

MAX_DRAFT_BODY_CHARS = 50_000


async def read_draft(
    client: ICloudMailClient, *, folder: str, uidvalidity: int, uid: int
) -> OutgoingMail:
    """Returns a saved draft's content without marking it as read."""
    return await client.run(
        "edit_draft", lambda session: _read_draft(session, folder, uidvalidity, uid)
    )


async def save_draft(
    client: ICloudMailClient,
    operation: str,
    message: EmailMessage,
    *,
    saved_at: datetime,
    replaces: tuple[int, int] | None = None,
) -> tuple[str, int, int] | None:
    """Saves the message in Drafts and returns its (folder, UIDVALIDITY, UID) when known.

    With `replaces`, a (UIDVALIDITY, UID) in Drafts, the earlier draft is removed after the
    new one is saved, so a failure in between leaves both.
    """

    def work(session: DraftsSession) -> tuple[str, int, int] | None:
        if replaces is not None and session.open_drafts() != replaces[0]:
            raise message_moved(operation, IntegrationFailureDisposition.NOT_DISPATCHED)
        saved = session.append_draft(message.as_bytes(), saved_at)
        if replaces is not None:
            session.remove_draft(replaces[1])
        return (decode_folder_name(session.drafts_folder()), *saved) if saved else None

    return await client.write(operation, work)


def _read_draft(session: ImapSession, folder: str, uidvalidity: int, uid: int) -> OutgoingMail:
    drafts = folder_wire_name(session.list_folders(), "drafts")
    if drafts is None or decode_folder_name(drafts).casefold() != folder.casefold():
        raise _refused("Only a message in Drafts can be edited.", "not_a_draft")
    fetched = fetch_message(session, decode_folder_name(drafts), uidvalidity, uid, "edit_draft")
    message = fetched.message
    if fetched.partial or any(message.iter_attachments()):
        # Rebuilding the draft would drop its files.
        raise _refused(
            "This draft has attachments, which can't be kept here. Edit it in iCloud Mail.",
            "draft_has_attachments",
        )
    plain, html = message_bodies(message)
    body_html = html if html is not None else _text_as_html(plain or "")
    if len(body_html) > MAX_DRAFT_BODY_CHARS:
        raise _refused(
            "This draft is too long to edit here. Edit it in iCloud Mail.", "draft_too_long"
        )
    in_reply_to = MESSAGE_ID.findall(header_text(message, "in-reply-to"))
    return OutgoingMail(
        to=plain_addresses(message, "to"),
        cc=plain_addresses(message, "cc"),
        bcc=plain_addresses(message, "bcc"),
        subject=" ".join(header_text(message, "subject").split()),
        body_html=body_html,
        in_reply_to=in_reply_to[0] if in_reply_to else None,
        references=MESSAGE_ID.findall(header_text(message, "references")),
    )


def _text_as_html(text: str) -> str:
    paragraphs = [part.strip() for part in text.replace("\r\n", "\n").split("\n\n")]
    return "".join(f"<p>{escape(part).replace(chr(10), '<br>')}</p>" for part in paragraphs if part)


def _refused(message: str, error_code: str) -> IntegrationValidationError:
    return IntegrationValidationError(
        message,
        provider_key=PROVIDER_KEY,
        operation="edit_draft",
        failure_disposition=IntegrationFailureDisposition.NOT_DISPATCHED,
        error_code=error_code,
    )
