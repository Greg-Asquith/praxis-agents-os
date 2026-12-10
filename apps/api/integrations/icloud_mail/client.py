# apps/api/integrations/icloud_mail/client.py

"""Read-only iCloud Mail IMAP sessions against Apple's fixed host."""

import asyncio
import imaplib
import re
import ssl
import threading
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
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

PROVIDER_KEY = "icloud_mail"
IMAP_HOST = "imap.mail.me.com"
IMAP_PORT = 993
TIMEOUT_SECONDS = 30
# Apple accepts more concurrent sessions than this; the cap is ours (iCloud terms §V.B.10).
MAX_SESSIONS_PER_ACCOUNT = 3
RECONNECT_MESSAGE = (
    "Apple refused the app-specific password, or this address has no iCloud Mail. "
    "Replace the app-specific password in Integrations."
)

type LoginForm = Literal["name", "address"]
type OpenImap = Callable[[], imaplib.IMAP4]
type RejectedFn = Callable[[], Awaitable[None]]

# BODY[...] and RFC822 set \\Seen; only BODY.PEEK[...], BODYSTRUCTURE, and RFC822.SIZE don't.
_FETCH_MARKS_READ = re.compile(r"\bBODY(?!\.PEEK\[|STRUCTURE)|\bRFC822(?!\.SIZE)", re.IGNORECASE)
_session_limits: dict[str, threading.BoundedSemaphore] = {}
_session_limits_lock = threading.Lock()


class ImapSession:
    """The read-only IMAP commands Praxis sends; nothing here can set flags."""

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
        typ, _data = self._imap.select(quote(wire_name), readonly=True)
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

    def _check(self, response: tuple[str, list], command: str) -> list:
        typ, data = response
        if typ != "OK":
            raise _protocol_error(self._operation, command)
        return [item for item in data if item is not None]


class ICloudMailClient:
    """Opens one short IMAP session per call, off the event loop."""

    def __init__(
        self,
        *,
        account: str,
        password: str,
        login_form: LoginForm | None = None,
        connection_id: str | None = None,
        on_rejected: RejectedFn | None = None,
        open_imap: OpenImap | None = None,
    ) -> None:
        self._account = account.strip()
        self._password = password
        self._login_form = login_form
        self._connection_id = connection_id
        self._on_rejected = on_rejected
        self._open_imap = open_imap or _open_imap
        self.login_form: LoginForm | None = None

    async def run[T](self, operation: str, work: Callable[[ImapSession], T]) -> T:
        try:
            return await asyncio.to_thread(self._run_sync, operation, work)
        except IntegrationAuthError:
            if self._on_rejected is not None:
                await self._on_rejected()
            raise

    def _run_sync[T](self, operation: str, work: Callable[[ImapSession], T]) -> T:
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
            return self._session(operation, work)
        finally:
            limit.release()

    def _session[T](self, operation: str, work: Callable[[ImapSession], T]) -> T:
        imap = None
        try:
            imap = self._login(operation)
            return work(ImapSession(imap, operation=operation))
        except TimeoutError as exc:
            raise IntegrationTimeoutError(
                "iCloud Mail didn't respond in time. Try again shortly.",
                provider_key=PROVIDER_KEY,
                connection_id=self._connection_id,
                operation=operation,
                original_error=exc,
            ) from exc
        except (OSError, imaplib.IMAP4.abort) as exc:
            raise IntegrationConnectionError(
                "Couldn't reach iCloud Mail. Try again shortly.",
                provider_key=PROVIDER_KEY,
                connection_id=self._connection_id,
                operation=operation,
                original_error=exc,
                error_code="icloud_unavailable",
            ) from exc
        finally:
            if imap is not None:
                with suppress(OSError, imaplib.IMAP4.error):
                    imap.logout()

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
        raise IntegrationAuthError(
            RECONNECT_MESSAGE,
            provider_key=PROVIDER_KEY,
            connection_id=self._connection_id,
            operation=operation,
            failure_disposition=IntegrationFailureDisposition.REJECTED,
            error_code="reconnect_required",
        )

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


def _session_limit(account: str) -> threading.BoundedSemaphore:
    key = account.casefold()
    with _session_limits_lock:
        limit = _session_limits.get(key)
        if limit is None:
            limit = _session_limits[key] = threading.BoundedSemaphore(MAX_SESSIONS_PER_ACCOUNT)
        return limit


def _protocol_error(operation: str, command: str) -> IntegrationValidationError:
    return IntegrationValidationError(
        f"iCloud Mail refused the {command} request.",
        provider_key=PROVIDER_KEY,
        operation=operation,
        failure_disposition=IntegrationFailureDisposition.REJECTED,
    )
