# apps/api/integrations/icloud_calendar/client.py

"""CalDAV requests to Apple's iCloud hosts over the shared HTTP seam."""

import base64
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit
from xml.etree.ElementTree import Element, ParseError

import httpx2
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from core.exceptions.integration import (
    IntegrationAuthError,
    IntegrationError,
    IntegrationFailureDisposition,
    IntegrationNotFoundError,
    IntegrationPermissionError,
    IntegrationValidationError,
)
from services.integrations.http import IntegrationRequestPolicy, consume_stream_with_retries

PROVIDER_KEY = "icloud_calendar"
START_URL = "https://caldav.icloud.com/"
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_REDIRECTS = 3
NS = {
    "d": "DAV:",
    "c": "urn:ietf:params:xml:ns:caldav",
    "a": "http://apple.com/ns/ical/",
    "cs": "http://calendarserver.org/ns/",
}
RECONNECT_MESSAGE = (
    "Apple refused the app-specific password. Replace it for iCloud Calendar in Integrations."
)
CALENDAR_MISSING_MESSAGE = (
    "This calendar is no longer in iCloud. Refresh iCloud Calendar in Integrations."
)
EVENT_CHANGED_MESSAGE = (
    "The event changed in iCloud after the system read it. Read it again before trying again."
)

type RejectedFn = Callable[[], Awaitable[None]]


@dataclass(frozen=True)
class _Reply:
    status: int
    location: str | None
    body: bytes


class ICloudCalendarClient:
    """Sends PROPFIND and REPORT, plus PUT and DELETE for approved writes, to Apple hosts only."""

    def __init__(
        self,
        *,
        account: str,
        password: str,
        connection_id: str | None = None,
        on_rejected: RejectedFn | None = None,
        client: httpx2.AsyncClient | None = None,
    ) -> None:
        token = base64.b64encode(f"{account.strip()}:{password}".encode()).decode()
        self._authorization = f"Basic {token}"
        self._connection_id = connection_id
        self._on_rejected = on_rejected
        self._client = client

    async def propfind(self, url: str, body: str, *, depth: str, operation: str):
        return await self._xml("PROPFIND", url, body, depth=depth, operation=operation)

    async def report(self, url: str, body: str, *, operation: str):
        return await self._xml("REPORT", url, body, depth="1", operation=operation)

    async def write(
        self,
        method: str,
        url: str,
        *,
        operation: str,
        content: str | None = None,
        condition: dict[str, str],
    ) -> None:
        """Sends one conditional PUT or DELETE, never retried, so a lost reply is unverified."""
        headers = {"Authorization": self._authorization, **condition}
        if content is not None:
            headers["Content-Type"] = "text/calendar; charset=utf-8"
        reply = await self._rejecting(
            consume_stream_with_retries(
                method,
                apple_url(url, operation=operation),
                operation=operation,
                provider_key=PROVIDER_KEY,
                policy=IntegrationRequestPolicy.MUTATION,
                consume=lambda response: _bounded(response, operation),
                client=self._client,
                response_error_mapper=lambda response: self._write_error(response, operation),
                content=content.encode() if content is not None else None,
                headers=headers,
            )
        )
        # A redirect means iCloud stored nothing at this URL.
        if reply.status not in {200, 201, 204}:
            raise IntegrationValidationError(
                "iCloud Calendar didn't accept the change.",
                provider_key=PROVIDER_KEY,
                operation=operation,
                failure_disposition=IntegrationFailureDisposition.REJECTED,
            )

    async def _rejecting[T](self, request: Awaitable[T]) -> T:
        try:
            return await request
        except IntegrationAuthError:
            if self._on_rejected is not None:
                await self._on_rejected()
            raise

    async def _xml(
        self, method: str, url: str, body: str, *, depth: str, operation: str
    ) -> tuple[str, Element]:
        """Returns the URL that answered and its parsed multistatus body."""
        final_url, content = await self._rejecting(self._send(method, url, body, depth, operation))
        try:
            return final_url, fromstring(content)
        except (ParseError, DefusedXmlException) as exc:
            raise _unreadable(operation, exc) from exc

    async def _send(
        self, method: str, url: str, body: str, depth: str, operation: str
    ) -> tuple[str, bytes]:
        for _ in range(MAX_REDIRECTS + 1):
            url = apple_url(url, operation=operation)
            reply = await consume_stream_with_retries(
                method,
                url,
                operation=operation,
                provider_key=PROVIDER_KEY,
                policy=IntegrationRequestPolicy.READ,
                consume=lambda response: _bounded(response, operation),
                client=self._client,
                response_error_mapper=lambda response: self._error(response, operation),
                content=body.encode(),
                headers={
                    "Authorization": self._authorization,
                    "Content-Type": "application/xml; charset=utf-8",
                    "Depth": depth,
                },
            )
            if reply.status in {301, 302, 307, 308} and reply.location:
                url = urljoin(url, reply.location)
                continue
            if reply.status != 207:
                raise _unreadable(operation)
            return url, reply.body
        raise _unreadable(operation)

    def _error(self, response: httpx2.Response, operation: str) -> IntegrationError | None:
        if response.status_code == 401:
            return IntegrationAuthError(
                RECONNECT_MESSAGE,
                provider_key=PROVIDER_KEY,
                connection_id=self._connection_id,
                operation=operation,
                failure_disposition=IntegrationFailureDisposition.REJECTED,
                error_code="reconnect_required",
            )
        # Apple doesn't document which it sends for a deleted calendar, so both mean it has gone.
        if response.status_code in {403, 404}:
            return IntegrationNotFoundError(
                CALENDAR_MISSING_MESSAGE,
                provider_key=PROVIDER_KEY,
                connection_id=self._connection_id,
                operation=operation,
                failure_disposition=IntegrationFailureDisposition.REJECTED,
                error_code="calendar_missing",
            )
        return None

    def _write_error(self, response: httpx2.Response, operation: str) -> IntegrationError | None:
        context = {
            "provider_key": PROVIDER_KEY,
            "connection_id": self._connection_id,
            "operation": operation,
            "failure_disposition": IntegrationFailureDisposition.REJECTED,
        }
        if response.status_code == 403:
            return IntegrationPermissionError(
                "iCloud refused the change. You may only be able to view this calendar.",
                error_code="calendar_read_only",
                **context,
            )
        if response.status_code == 404 and operation != "create_event":
            return IntegrationNotFoundError(
                "That event is no longer in iCloud.", error_code="event_missing", **context
            )
        if response.status_code == 412:
            return IntegrationValidationError(
                EVENT_CHANGED_MESSAGE, error_code="event_changed", **context
            )
        return self._error(response, operation)


def apple_url(url: str, *, operation: str) -> str:
    """Returns the URL when it is HTTPS on an iCloud host; any other target fails."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if (
        parts.scheme != "https"
        or parts.port not in {None, 443}
        or parts.username
        or not (host == "icloud.com" or host.endswith(".icloud.com"))
    ):
        raise IntegrationValidationError(
            "iCloud Calendar pointed to a server outside iCloud, so Praxis stopped.",
            provider_key=PROVIDER_KEY,
            operation=operation,
            failure_disposition=IntegrationFailureDisposition.REJECTED,
            error_code="untrusted_host",
        )
    return url


async def _bounded(response: httpx2.Response, operation: str) -> _Reply:
    body = bytearray()
    async for chunk in response.aiter_bytes():
        if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
            raise IntegrationValidationError(
                "iCloud Calendar returned too much data. Ask for a shorter time window.",
                provider_key=PROVIDER_KEY,
                operation=operation,
                error_code="response_too_large",
            )
        body.extend(chunk)
    return _Reply(response.status_code, response.headers.get("Location"), bytes(body))


def _unreadable(
    operation: str, original_error: Exception | None = None
) -> IntegrationValidationError:
    return IntegrationValidationError(
        "iCloud Calendar returned a response Praxis couldn't read.",
        provider_key=PROVIDER_KEY,
        operation=operation,
        original_error=original_error,
    )
