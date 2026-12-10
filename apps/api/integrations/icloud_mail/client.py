# apps/api/integrations/icloud_mail/client.py

"""iCloud Mail IMAP sessions, draft saves, and SMTP sends against Apple's fixed hosts."""

import asyncio
import imaplib
import re
import smtplib
import ssl
import threading
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from datetime import datetime
from email.message import EmailMessage
from typing import Literal

from core.exceptions.integration import (
    IntegrationAuthError,
    IntegrationConnectionError,
    IntegrationFailureDisposition,
    IntegrationNotFoundError,
    IntegrationRateLimitError,
    IntegrationTimeoutError,
    IntegrationValidationError,
)

from .folders import folder_wire_name

PROVIDER_KEY = "icloud_mail"
IMAP_HOST = "imap.mail.me.com"
IMAP_PORT = 993
SMTP_HOST = "smtp.mail.me.com"
SMTP_PORT = 587
TIMEOUT_SECONDS = 30
# Apple accepts more concurrent sessions than this; the cap is ours (iCloud terms §V.B.10).
MAX_SESSIONS_PER_ACCOUNT = 3
RECONNECT_MESSAGE = (
    "Apple refused the app-specific password, or this address has no iCloud Mail. "
    "Replace the app-specific password in Integrations."
)

type LoginForm = Literal["name", "address"]
type OpenImap = Callable[[], imaplib.IMAP4]
type OpenSmtp = Callable[[], smtplib.SMTP]
type RejectedFn = Callable[[], Awaitable[None]]

# BODY[...] and RFC822 set \\Seen; only BODY.PEEK[...], BODYSTRUCTURE, and RFC822.SIZE don't.
_FETCH_MARKS_READ = re.compile(r"\bBODY(?!\.PEEK\[|STRUCTURE)|\bRFC822(?!\.SIZE)", re.IGNORECASE)
_APPENDUID = re.compile(rb"\[APPENDUID (\d+) (\d+)\]")
_session_limits: dict[str, threading.BoundedSemaphore] = {}
_session_limits_lock = threading.Lock()


class ImapSession:
    """The read-only IMAP commands Praxis sends; nothing here can change a message."""

    def __init__(self, imap: imaplib.IMAP4, *, operation: str) -> None:
        self._imap = imap
        self._operation = operation

    def list_folders(self) -> list[bytes | tuple[bytes, bytes]]:
        return self._check(self._imap.list('""', '"*"'), "LIST")

    def status(self, wire_name: str) -> bytes:
        data = self._check(self._imap.status(quote(wire_name), "(MESSAGES UNSEEN)"), "STATUS")
        first = data[0] if data else b""
        return first[1] if isinstance(first, tuple) else first

    def examine(self, wire_name: str) -> int:
        """Opens a folder read-only and returns its UIDVALIDITY."""
        return self._open(wire_name, readonly=True)

    def _open(self, wire_name: str, *, readonly: bool) -> int:
        typ, _data = self._imap.select(quote(wire_name), readonly=readonly)
        if typ != "OK":
            raise IntegrationNotFoundError(
                "That folder doesn't exist in this mailbox. List folders to find its name.",
                provider_key=PROVIDER_KEY,
                operation=self._operation,
                error_code="folder_not_found",
            )
        _typ, values = self._imap.response("UIDVALIDITY")
        try:
            return int(values[0])
        except (IndexError, TypeError, ValueError) as exc:
            raise _protocol_error(self._operation, "UIDVALIDITY") from exc

    def uid_search(self, criteria: Sequence[str], literal: bytes | None = None) -> list[int]:
        # US-ASCII is the only charset RFC 3501 requires, so UTF-8 is named only when needed.
        charset: tuple[str, ...] = ()
        if literal is not None:
            self._imap.literal = literal
            charset = ("CHARSET", "UTF-8")
        data = self._check(self._imap.uid("SEARCH", *charset, *criteria), "SEARCH")
        raw = data[0] if data and isinstance(data[0], bytes) else b""
        return [int(value) for value in raw.split() if value.isdigit()]

    def uid_fetch(self, uids: Sequence[int], items: str) -> list[bytes | tuple[bytes, bytes]]:
        if _FETCH_MARKS_READ.search(items):
            raise ValueError("iCloud Mail fetches must read with BODY.PEEK")
        uid_set = ",".join(str(uid) for uid in uids)
        return self._check(self._imap.uid("FETCH", uid_set, items), "FETCH")

    def _check(
        self,
        response: tuple[str, list],
        command: str,
        disposition: IntegrationFailureDisposition = IntegrationFailureDisposition.REJECTED,
    ) -> list:
        typ, data = response
        if typ != "OK":
            raise _protocol_error(self._operation, command, disposition)
        return [item for item in data if item is not None]


class DraftsSession(ImapSession):
    """Adds the IMAP writes for drafts: saving one and removing the one it replaces."""

    def __init__(self, imap: imaplib.IMAP4, *, operation: str) -> None:
        super().__init__(imap, operation=operation)
        # True once a write command has gone, so a lost reply after it is reported as unknown.
        self.wrote = False
        self._drafts: str | None = None

    def drafts_folder(self) -> str:
        """Returns the wire name of the Drafts folder, the only folder this session writes to."""
        if self._drafts is None:
            self._drafts = folder_wire_name(self.list_folders(), "drafts")
        if self._drafts is None:
            raise IntegrationNotFoundError(
                "This mailbox has no Drafts folder. Create one in iCloud Mail, then try again.",
                provider_key=PROVIDER_KEY,
                operation=self._operation,
                failure_disposition=IntegrationFailureDisposition.NOT_DISPATCHED,
                error_code="drafts_folder_missing",
            )
        return self._drafts

    def open_drafts(self) -> int:
        """Opens Drafts for writing and returns its UIDVALIDITY."""
        return self._open(self.drafts_folder(), readonly=False)

    def append_draft(self, raw: bytes, saved_at: datetime) -> tuple[int, int] | None:
        """Saves a message in Drafts; returns its (UIDVALIDITY, UID) when Apple reports them."""
        folder = quote(self.drafts_folder())
        self.wrote = True
        data = self._check(self._imap.append(folder, "(\\Draft \\Seen)", saved_at, raw), "APPEND")
        match = _APPENDUID.search(data[0] if data and isinstance(data[0], bytes) else b"")
        return (int(match.group(1)), int(match.group(2))) if match else None

    def remove_draft(self, uid: int) -> None:
        """Removes one message from the open Drafts folder; UID EXPUNGE leaves the rest."""
        self.wrote = True
        unknown = IntegrationFailureDisposition.AMBIGUOUS
        store = self._imap.uid("STORE", str(uid), "+FLAGS.SILENT", "(\\Deleted)")
        self._check(store, "STORE", unknown)
        self._check(self._imap.uid("EXPUNGE", str(uid)), "EXPUNGE", unknown)


class SentSession(ImapSession):
    """Adds one IMAP write: filing a copy of a sent email in Sent Messages."""

    def file_sent(self, raw: bytes, message_id: str, sent_at: datetime) -> None:
        wire_name = folder_wire_name(self.list_folders(), "sent")
        if wire_name is None:
            raise IntegrationNotFoundError(
                "This mailbox has no Sent Messages folder.",
                provider_key=PROVIDER_KEY,
                operation=self._operation,
                error_code="sent_folder_missing",
            )
        self.examine(wire_name)
        # Skips the copy when it is already there, so a second try can't file it twice.
        if self.uid_search(["HEADER", "Message-ID", quote(message_id)]):
            return
        self._check(self._imap.append(quote(wire_name), "(\\Seen)", sent_at, raw), "APPEND")


class ICloudMailClient:
    """Opens one short IMAP or SMTP session per call, off the event loop."""

    def __init__(
        self,
        *,
        account: str,
        password: str,
        login_form: LoginForm | None = None,
        connection_id: str | None = None,
        on_rejected: RejectedFn | None = None,
        open_imap: OpenImap | None = None,
        open_smtp: OpenSmtp | None = None,
    ) -> None:
        self._account = account.strip()
        self._password = password
        self._login_form = login_form
        self._connection_id = connection_id
        self._on_rejected = on_rejected
        self._open_imap = open_imap or _open_imap
        self._open_smtp = open_smtp or _open_smtp
        self.login_form: LoginForm | None = None

    async def run[T](self, operation: str, work: Callable[[ImapSession], T]) -> T:
        return await self._off_loop(operation, lambda: self._session(operation, work, ImapSession))

    async def write[T](self, operation: str, work: Callable[[DraftsSession], T]) -> T:
        """Runs draft saves; a failure after the first write command is reported as unknown."""
        return await self._off_loop(
            operation, lambda: self._session(operation, work, DraftsSession)
        )

    async def send(self, operation: str, message: EmailMessage, recipients: Sequence[str]) -> None:
        """Sends one message over SMTP; recipients include Bcc, which the headers leave out."""
        await self._off_loop(operation, lambda: self._send(operation, message, list(recipients)))

    async def file_sent(
        self, operation: str, message: EmailMessage, message_id: str, sent_at: datetime
    ) -> None:
        """Files a copy in Sent Messages; Apple's SMTP server doesn't keep one."""
        raw = message.as_bytes()
        await self._off_loop(
            operation,
            lambda: self._session(
                operation, lambda session: session.file_sent(raw, message_id, sent_at), SentSession
            ),
        )

    async def _off_loop[T](self, operation: str, work: Callable[[], T]) -> T:
        try:
            return await asyncio.to_thread(self._limited, operation, work)
        except IntegrationAuthError:
            if self._on_rejected is not None:
                await self._on_rejected()
            raise

    def _limited[T](self, operation: str, work: Callable[[], T]) -> T:
        limit = _session_limit(self._account)
        if not limit.acquire(timeout=TIMEOUT_SECONDS):
            raise IntegrationRateLimitError(
                "Too many iCloud Mail requests are running at once. Try again shortly.",
                provider_key=PROVIDER_KEY,
                connection_id=self._connection_id,
                operation=operation,
                failure_disposition=IntegrationFailureDisposition.NOT_DISPATCHED,
            )
        try:
            return work()
        finally:
            limit.release()

    def _session[T, S: ImapSession](
        self, operation: str, work: Callable[[S], T], session_type: type[S]
    ) -> T:
        imap = None
        session = None
        try:
            imap = self._login(operation)
            session = session_type(imap, operation=operation)
            return work(session)
        except TimeoutError as exc:
            raise IntegrationTimeoutError(
                "iCloud Mail didn't respond in time. Try again shortly.",
                provider_key=PROVIDER_KEY,
                connection_id=self._connection_id,
                operation=operation,
                original_error=exc,
                failure_disposition=_write_disposition(session_type, session),
            ) from exc
        except (OSError, imaplib.IMAP4.error) as exc:
            raise IntegrationConnectionError(
                "Couldn't reach iCloud Mail. Try again shortly.",
                provider_key=PROVIDER_KEY,
                connection_id=self._connection_id,
                operation=operation,
                original_error=exc,
                failure_disposition=_write_disposition(session_type, session),
                error_code="icloud_unavailable",
            ) from exc
        finally:
            if imap is not None:
                with suppress(OSError, imaplib.IMAP4.error):
                    imap.logout()

    def _send(self, operation: str, message: EmailMessage, recipients: list[str]) -> None:
        smtp = None
        data_sent = False
        try:
            smtp = self._open_smtp()
            smtp.starttls(context=ssl.create_default_context())
            # Apple's SMTP username is the full address, unlike IMAP's name part.
            smtp.login(self._account, self._password)
            self._envelope(smtp, operation, recipients)
            data_sent = True
            code, reply = smtp.data(message.as_bytes())
            # smtplib returns the reply to the message itself, so a refusal isn't raised.
            if code != 250:
                raise smtplib.SMTPDataError(code, reply)
        except smtplib.SMTPAuthenticationError as exc:
            raise self._reconnect(operation) from exc
        except smtplib.SMTPResponseException as exc:
            # A coded refusal means Apple didn't take the message.
            raise IntegrationValidationError(
                f"iCloud Mail refused the email ({exc.smtp_code}). Nothing was sent.",
                provider_key=PROVIDER_KEY,
                connection_id=self._connection_id,
                operation=operation,
                failure_disposition=IntegrationFailureDisposition.REJECTED,
                error_code="send_refused",
            ) from exc
        except (TimeoutError, OSError, smtplib.SMTPException) as exc:
            # Once the data is out, a lost reply leaves the send unknown.
            raise IntegrationConnectionError(
                "iCloud Mail didn't confirm the send."
                if data_sent
                else "Couldn't reach iCloud Mail. Nothing was sent. Try again shortly.",
                provider_key=PROVIDER_KEY,
                connection_id=self._connection_id,
                operation=operation,
                original_error=exc,
                failure_disposition=IntegrationFailureDisposition.AMBIGUOUS
                if data_sent
                else IntegrationFailureDisposition.NOT_DISPATCHED,
                error_code=None if data_sent else "icloud_unavailable",
            ) from exc
        finally:
            if smtp is not None:
                with suppress(OSError, smtplib.SMTPException):
                    smtp.quit()

    def _envelope(self, smtp: smtplib.SMTP, operation: str, recipients: list[str]) -> None:
        """Names every recipient before any data, so one refusal sends to nobody."""
        smtp.ehlo_or_helo_if_needed()
        code, _reply = smtp.mail(self._account)
        if code != 250:
            raise smtplib.SMTPSenderRefused(code, b"", self._account)
        for recipient in recipients:
            code, _reply = smtp.rcpt(recipient)
            if code not in {250, 251}:
                smtp.rset()
                raise IntegrationValidationError(
                    f"iCloud Mail refused the recipient {recipient}. Nothing was sent.",
                    provider_key=PROVIDER_KEY,
                    connection_id=self._connection_id,
                    operation=operation,
                    failure_disposition=IntegrationFailureDisposition.REJECTED,
                    error_code="recipient_refused",
                )

    def _reconnect(self, operation: str) -> IntegrationAuthError:
        return IntegrationAuthError(
            RECONNECT_MESSAGE,
            provider_key=PROVIDER_KEY,
            connection_id=self._connection_id,
            operation=operation,
            failure_disposition=IntegrationFailureDisposition.REJECTED,
            error_code="reconnect_required",
        )

    def _login(self, operation: str) -> imaplib.IMAP4:
        for form in self._login_order():
            imap = self._open_imap()
            imap.debug = 0
            try:
                imap.login(_username(self._account, form), self._password)
            except imaplib.IMAP4.abort:
                raise
            except imaplib.IMAP4.error as exc:
                imap.shutdown()
                if "AUTHENTICATIONFAILED" not in str(exc):
                    raise _protocol_error(operation, "LOGIN") from exc
                continue
            self.login_form = form
            return imap
        raise self._reconnect(operation)

    def _login_order(self) -> tuple[LoginForm, ...]:
        # Apple asks for the name part first and the full address as a fallback.
        if "@" not in self._account:
            return ("name",)
        if self._login_form == "address":
            return ("address", "name")
        return ("name", "address")


def quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _username(account: str, form: LoginForm) -> str:
    return account.split("@", 1)[0] if form == "name" else account


def _open_imap() -> imaplib.IMAP4:
    return imaplib.IMAP4_SSL(
        IMAP_HOST,
        IMAP_PORT,
        ssl_context=ssl.create_default_context(),
        timeout=TIMEOUT_SECONDS,
    )


def _open_smtp() -> smtplib.SMTP:
    smtp = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT_SECONDS)
    smtp.set_debuglevel(0)
    return smtp


def _session_limit(account: str) -> threading.BoundedSemaphore:
    key = account.casefold()
    with _session_limits_lock:
        limit = _session_limits.get(key)
        if limit is None:
            limit = _session_limits[key] = threading.BoundedSemaphore(MAX_SESSIONS_PER_ACCOUNT)
        return limit


def _write_disposition(
    session_type: type[ImapSession], session: ImapSession | None
) -> IntegrationFailureDisposition | None:
    # Reads have no effect to report; a draft save is unknown once a write command has gone.
    if session_type is not DraftsSession:
        return None
    if isinstance(session, DraftsSession) and session.wrote:
        return IntegrationFailureDisposition.AMBIGUOUS
    return IntegrationFailureDisposition.NOT_DISPATCHED


def _protocol_error(
    operation: str,
    command: str,
    disposition: IntegrationFailureDisposition = IntegrationFailureDisposition.REJECTED,
) -> IntegrationValidationError:
    return IntegrationValidationError(
        f"iCloud Mail refused the {command} request.",
        provider_key=PROVIDER_KEY,
        operation=operation,
        failure_disposition=disposition,
    )
