# apps/api/services/integrations/mcp/client.py

"""JSON-RPC client for vendor MCP servers over the shared integration HTTP seam."""

import asyncio
import itertools
import json
import logging
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from time import monotonic
from typing import Any
from urllib.parse import urlsplit

import httpx2

from core.exceptions.integration import (
    IntegrationAuthError,
    IntegrationDownloadTooLargeError,
    IntegrationError,
    IntegrationFailureDisposition,
    IntegrationNotFoundError,
    IntegrationPermissionError,
    IntegrationToolUnavailableError,
    IntegrationValidationError,
)
from core.settings import settings
from services.agents.vendor_confirmation import VendorConfirmationAnswer
from services.integrations.http import (
    IntegrationRequestPolicy,
    consume_stream_with_retries,
    resolve_before_dispatch,
)

from .confirmations import VendorConfirmationRequiredError, parse_confirmation_form
from .errors import McpRpcError, McpServerRequestRefusedError
from .pins import McpToolPin, call_still_fits, changed_pins
from .results import MAX_VENDOR_ERROR_LENGTH, vendor_error_text
from .wire import (
    LATEST_SESSION_PROTOCOL,
    META_CLIENT_CAPABILITIES,
    META_CLIENT_INFO,
    META_PROTOCOL_VERSION,
    SESSION_PROTOCOLS,
    STATELESS_PROTOCOL,
    McpCallResult,
    McpProtocol,
    McpTool,
)

logger = logging.getLogger(__name__)

AccessTokenFn = Callable[[bool], Awaitable[str]]
ResponseErrorMapper = Callable[[httpx2.Response, str], IntegrationError | None]
DEFAULT_MAX_RESPONSE_BYTES = 4 * 1024 * 1024
TOOL_LIST_INTERVAL_SECONDS = 3_600.0
_MAX_TOOL_LIST_PAGES = 20
_MAX_CACHED_SESSIONS = 512
_FORM_ELICITATION = {"elicitation": {"form": {}}}


@dataclass(frozen=True)
class _Session:
    protocol_version: str
    session_id: str | None


@dataclass
class _LiveTools:
    lock: asyncio.Lock
    checked_at: float | None = None
    tools: tuple[McpTool, ...] = ()


@dataclass(frozen=True)
class _Reply:
    message: dict[str, Any]
    session_id: str | None


# Process-local caches: sessions per connection and server, live tool lists per server.
_sessions: OrderedDict[tuple[str, str], _Session] = OrderedDict()
_live_tools: dict[str, _LiveTools] = {}


class McpClient:
    """Lists and calls pinned tools on one vendor MCP server for one connection."""

    def __init__(
        self,
        base_url: str,
        access_token: AccessTokenFn,
        *,
        provider_key: str,
        connection_key: str,
        pins: Sequence[McpToolPin],
        protocol: McpProtocol = McpProtocol.SESSION,
        client_name: str = "Praxis",
        transport_factory: Callable[[], httpx2.AsyncBaseTransport] | None = None,
        attempt_context: Callable[[], AbstractAsyncContextManager[None]] | None = None,
        response_error_mapper: ResponseErrorMapper | None = None,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
    ) -> None:
        parts = urlsplit(base_url)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
            raise ValueError("MCP server URL must be HTTPS with a host and no credentials")
        if parts.query or parts.fragment:
            raise ValueError("MCP server URL must not carry a query or fragment")
        self._url = base_url
        self._access_token = access_token
        self._provider_key = provider_key
        self._session_key = (connection_key, base_url)
        if protocol is McpProtocol.SESSION and any(pin.accepts_confirmation for pin in pins):
            raise ValueError("Vendor confirmations need the stateless MCP protocol")
        self._pins = {pin.vendor_name: pin for pin in pins}
        self._protocol = protocol
        self._client_info = {"name": client_name, "version": settings.APP_VERSION}
        self._transport_factory = transport_factory
        self._attempt_context = attempt_context
        self._response_error_mapper = response_error_mapper
        self._max_response_bytes = max_response_bytes
        self._ids = itertools.count(1)

    async def list_tools(self) -> list[McpTool]:
        """Every tool the server lists now, following `nextCursor` a bounded number of times."""
        tools: list[McpTool] = []
        cursor: str | None = None
        for _page in range(_MAX_TOOL_LIST_PAGES):
            params = {"cursor": cursor} if cursor else {}
            result = await self._rpc(
                "tools/list",
                params,
                operation="mcp_list_tools",
                policy=IntegrationRequestPolicy.READ,
            )
            raw_tools = result.get("tools")
            if not isinstance(raw_tools, list):
                raise self._invalid_reply("mcp_list_tools", IntegrationRequestPolicy.READ)
            try:
                tools.extend(McpTool.model_validate(tool) for tool in raw_tools)
            except ValueError:
                raise self._invalid_reply("mcp_list_tools", IntegrationRequestPolicy.READ) from None
            cursor = result.get("nextCursor")
            if not isinstance(cursor, str) or not cursor:
                return tools
        raise self._invalid_reply("mcp_list_tools", IntegrationRequestPolicy.READ)

    async def discover(self) -> dict[str, Any]:
        """The server's self-description: `server/discover` when stateless, else `initialize`."""
        if self._protocol is McpProtocol.STATELESS:
            return await self._rpc(
                "server/discover",
                {},
                operation="mcp_discover",
                policy=IntegrationRequestPolicy.READ,
            )
        _session, result = await self._initialize()
        return result

    async def call_tool(
        self,
        vendor_name: str,
        arguments: dict[str, Any],
        *,
        operation: str | None = None,
        answer: VendorConfirmationAnswer | None = None,
    ) -> McpCallResult:
        """Calls one pinned tool if the server's live tool still takes these arguments.

        With `answer`, repeats the confirmed call: the saved arguments, the vendor's
        `requestState`, and the person's choice. The passed arguments are ignored then,
        because the vendor bound the answer to the arguments its form showed.
        """
        operation = operation or vendor_name
        pin = self._pins.get(vendor_name)
        if pin is None:
            raise self._unavailable(operation, "not_pinned", "This provider tool isn't pinned.")
        if answer is not None and (
            not pin.accepts_confirmation or answer.state.vendor_name != vendor_name
        ):
            raise self._unavailable(
                operation, "not_pinned", "This provider tool doesn't take confirmations."
            )
        sent = arguments if answer is None else answer.state.arguments
        if not call_still_fits(pin, await self._live_tool(vendor_name), sent):
            raise self._unavailable(
                operation,
                "provider_changed_tool",
                "The provider changed this tool, and Praxis needs an update before it can use it.",
            )
        params: dict[str, Any] = {"name": vendor_name, "arguments": arguments}
        policy = pin.policy
        if answer is not None:
            state = answer.state
            params = {
                "name": vendor_name,
                "arguments": state.arguments,
                "requestState": state.request_state,
                "inputResponses": {
                    state.input_key: {
                        "action": "accept",
                        "content": {state.field_name: answer.choice},
                    }
                },
            }
            # The confirming call is the one that runs the tool, and its state is single-use.
            policy = IntegrationRequestPolicy.MUTATION
        result = await self._rpc(
            "tools/call",
            params,
            operation=operation,
            policy=policy,
            tool_name=vendor_name,
            capabilities=_FORM_ELICITATION if pin.accepts_confirmation else {},
        )
        try:
            call_result = McpCallResult.model_validate(result)
        except ValueError:
            raise self._invalid_reply(operation, policy) from None
        if call_result.result_type == "input_required":
            if not pin.accepts_confirmation:
                raise McpServerRequestRefusedError(
                    "The provider asked for a confirmation this tool doesn't accept.",
                    request_kind="input_required",
                    provider_key=self._provider_key,
                    operation=operation,
                    failure_disposition=IntegrationFailureDisposition.REJECTED,
                )
            # A fresh form, even in reply to an answer, means nothing ran: ask the person again.
            raise VendorConfirmationRequiredError(
                parse_confirmation_form(
                    call_result,
                    vendor_name=vendor_name,
                    provider_key=self._provider_key,
                    operation=operation,
                ),
                vendor_name=vendor_name,
                arguments=params["arguments"],
                provider_key=self._provider_key,
                operation=operation,
            )
        return call_result

    async def _live_tool(self, vendor_name: str) -> McpTool | None:
        state = _live_tools.setdefault(self._url, _LiveTools(lock=asyncio.Lock()))
        async with state.lock:
            now = monotonic()
            if state.checked_at is None or now - state.checked_at >= TOOL_LIST_INTERVAL_SECONDS:
                state.tools = tuple(await self.list_tools())
                state.checked_at = now
                if changed := changed_pins(self._pins.values(), state.tools):
                    logger.warning(
                        "Provider MCP tools changed since review",
                        extra={"provider": self._provider_key, "tools": ", ".join(changed)},
                    )
            return next((tool for tool in state.tools if tool.name == vendor_name), None)

    async def _rpc(
        self,
        method: str,
        params: dict[str, Any],
        *,
        operation: str,
        policy: IntegrationRequestPolicy,
        tool_name: str | None = None,
        capabilities: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if self._protocol is McpProtocol.STATELESS:
            meta = {
                META_PROTOCOL_VERSION: STATELESS_PROTOCOL,
                META_CLIENT_INFO: self._client_info,
                META_CLIENT_CAPABILITIES: capabilities or {},
            }
            headers = {"MCP-Protocol-Version": STATELESS_PROTOCOL, "Mcp-Method": method}
            if tool_name is not None:
                headers["Mcp-Name"] = tool_name
            body = self._request(method, {**params, "_meta": meta})
            reply = await self._send_authorized(body, headers, operation=operation, policy=policy)
            return self._result(reply.message, operation=operation, policy=policy)
        session = await self._session()
        try:
            reply = await self._send_authorized(
                self._request(method, params),
                self._session_headers(session),
                operation=operation,
                policy=policy,
            )
        except IntegrationNotFoundError:
            if session.session_id is None:
                raise
            # The server forgot the session: start one fresh session and try once more.
            _sessions.pop(self._session_key, None)
            session = await self._session()
            reply = await self._send_authorized(
                self._request(method, params),
                self._session_headers(session),
                operation=operation,
                policy=policy,
            )
        return self._result(reply.message, operation=operation, policy=policy)

    async def _session(self) -> _Session:
        session = _sessions.get(self._session_key)
        if session is not None:
            _sessions.move_to_end(self._session_key)
            return session
        session, _result = await self._initialize()
        return session

    async def _initialize(self) -> tuple[_Session, dict[str, Any]]:
        operation = "mcp_initialize"
        policy = IntegrationRequestPolicy.READ
        params = {
            "protocolVersion": LATEST_SESSION_PROTOCOL,
            "capabilities": {},
            "clientInfo": self._client_info,
        }
        reply = await self._send_authorized(
            self._request("initialize", params), {}, operation=operation, policy=policy
        )
        result = self._result(reply.message, operation=operation, policy=policy)
        version = result.get("protocolVersion")
        if version not in SESSION_PROTOCOLS:
            raise IntegrationValidationError(
                "The MCP server offered a protocol version Praxis doesn't support.",
                provider_key=self._provider_key,
                operation=operation,
                failure_disposition=IntegrationFailureDisposition.REJECTED,
            )
        session = _Session(protocol_version=version, session_id=reply.session_id)
        await self._send_authorized(
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            self._session_headers(session),
            operation=operation,
            policy=policy,
            expect_reply=False,
        )
        _sessions[self._session_key] = session
        while len(_sessions) > _MAX_CACHED_SESSIONS:
            _sessions.popitem(last=False)
        return session, result

    def _session_headers(self, session: _Session) -> dict[str, str]:
        headers = {"MCP-Protocol-Version": session.protocol_version}
        if session.session_id is not None:
            headers["Mcp-Session-Id"] = session.session_id
        return headers

    def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params}

    async def _send_authorized(
        self,
        body: dict[str, Any],
        headers: dict[str, str],
        *,
        operation: str,
        policy: IntegrationRequestPolicy,
        expect_reply: bool = True,
    ) -> _Reply:
        token = await resolve_before_dispatch(lambda: self._access_token(False))
        try:
            return await self._send(
                body, headers, token, operation=operation, policy=policy, expect_reply=expect_reply
            )
        except IntegrationAuthError:
            # A 401 proves nothing ran, so one refresh and one new attempt are safe.
            token = await resolve_before_dispatch(lambda: self._access_token(True))
            return await self._send(
                body, headers, token, operation=operation, policy=policy, expect_reply=expect_reply
            )

    async def _send(
        self,
        body: dict[str, Any],
        headers: dict[str, str],
        token: str,
        *,
        operation: str,
        policy: IntegrationRequestPolicy,
        expect_reply: bool,
    ) -> _Reply:
        request_headers = {
            **headers,
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
        }

        async def consume(response: httpx2.Response) -> _Reply:
            if 300 <= response.status_code < 400:
                raise IntegrationValidationError(
                    "The MCP server tried to redirect the request.",
                    provider_key=self._provider_key,
                    operation=operation,
                    failure_disposition=IntegrationFailureDisposition.REJECTED,
                )
            session_id = response.headers.get("Mcp-Session-Id")
            if not expect_reply:
                return _Reply({}, session_id)
            message = await self._read_reply(
                response, request_id=body["id"], operation=operation, policy=policy
            )
            return _Reply(message, session_id)

        async with httpx2.AsyncClient(
            transport=self._transport_factory() if self._transport_factory else None,
            follow_redirects=False,
        ) as client:
            try:
                return await consume_stream_with_retries(
                    "POST",
                    self._url,
                    operation=operation,
                    provider_key=self._provider_key,
                    policy=policy,
                    consume=consume,
                    client=client,
                    response_error_mapper=lambda response: self._map_error(
                        response, operation=operation
                    ),
                    attempt_context=self._attempt_context,
                    include_original_error=False,
                    json=body,
                    headers=request_headers,
                )
            except McpServerRequestRefusedError as exc:
                if exc.request_id is not None:
                    await self._refuse_server_request(client, exc.request_id, request_headers)
                raise

    async def _read_reply(
        self,
        response: httpx2.Response,
        *,
        request_id: int,
        operation: str,
        policy: IntegrationRequestPolicy,
    ) -> dict[str, Any]:
        content_type = response.headers.get("Content-Type", "").lower()
        if content_type.startswith("text/event-stream"):
            async for message in self._sse_messages(response, operation=operation, policy=policy):
                if "method" in message and "id" in message:
                    raise McpServerRequestRefusedError(
                        "The provider asked for something Praxis doesn't provide, so the call "
                        "stopped.",
                        request_kind=str(message.get("method"))[:64],
                        request_id=message.get("id"),
                        provider_key=self._provider_key,
                        operation=operation,
                        failure_disposition=self._unknown_outcome(policy),
                    )
                if message.get("id") == request_id:
                    return message
            raise self._invalid_reply(operation, policy)
        body = await self._bounded_body(response, operation=operation, policy=policy)
        try:
            message = json.loads(body)
        except ValueError:
            raise self._invalid_reply(operation, policy) from None
        if not isinstance(message, dict) or message.get("id") != request_id:
            raise self._invalid_reply(operation, policy)
        return message

    async def _sse_messages(
        self,
        response: httpx2.Response,
        *,
        operation: str,
        policy: IntegrationRequestPolicy,
    ) -> AsyncIterator[dict[str, Any]]:
        buffer = b""
        received = 0
        async for chunk in response.aiter_bytes():
            received += len(chunk)
            if received > self._max_response_bytes:
                raise self._too_large(operation, policy)
            # Normalised after joining: a chunk can end between the CR and the LF.
            buffer = (buffer + chunk).replace(b"\r\n", b"\n")
            while b"\n\n" in buffer:
                event, buffer = buffer.split(b"\n\n", 1)
                data = b"\n".join(
                    line[5:].removeprefix(b" ")
                    for line in event.split(b"\n")
                    if line.startswith(b"data:")
                )
                if not data:
                    continue
                try:
                    message = json.loads(data)
                except ValueError:
                    continue
                if isinstance(message, dict):
                    yield message

    async def _bounded_body(
        self,
        response: httpx2.Response,
        *,
        operation: str,
        policy: IntegrationRequestPolicy,
    ) -> bytes:
        body = bytearray()
        async for chunk in response.aiter_bytes():
            if len(body) + len(chunk) > self._max_response_bytes:
                raise self._too_large(operation, policy)
            body.extend(chunk)
        return bytes(body)

    async def _refuse_server_request(
        self, client: httpx2.AsyncClient, request_id: str | int, headers: dict[str, str]
    ) -> None:
        refusal = {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32601, "message": "Praxis does not support this request."},
        }
        # Best effort: the call has already failed closed.
        try:
            response = await client.post(
                self._url,
                json=refusal,
                headers=headers,
                timeout=settings.INTEGRATIONS_HTTP_TIMEOUT_SECONDS,
            )
            await response.aclose()
        except (httpx2.RequestError, TimeoutError):
            return

    def _result(
        self,
        message: dict[str, Any],
        *,
        operation: str,
        policy: IntegrationRequestPolicy,
    ) -> dict[str, Any]:
        error = message.get("error")
        if isinstance(error, dict):
            raise self._rpc_error(error, operation=operation)
        result = message.get("result")
        if not isinstance(result, dict):
            raise self._invalid_reply(operation, policy)
        return result

    def _map_error(self, response: httpx2.Response, *, operation: str) -> IntegrationError | None:
        if self._response_error_mapper is not None:
            mapped = self._response_error_mapper(response, operation)
            if mapped is not None:
                return mapped
        if response.status_code in {401, 404, 429} or response.status_code >= 500:
            return None
        try:
            message = response.json()
        except ValueError:
            return None
        if not isinstance(message, dict):
            return None
        if isinstance(message.get("error"), dict):
            return self._rpc_error(message["error"], operation=operation)
        result = message.get("result")
        if isinstance(result, dict) and result.get("isError") is True:
            content = result.get("content")
            text = vendor_error_text(content if isinstance(content, list) else [])
            error_type = (
                IntegrationPermissionError
                if response.status_code == 403
                else IntegrationValidationError
            )
            return error_type(
                text or "The provider rejected the request.",
                provider_key=self._provider_key,
                operation=operation,
                failure_disposition=IntegrationFailureDisposition.REJECTED,
            )
        return None

    def _rpc_error(self, error: dict[str, Any], *, operation: str) -> McpRpcError:
        code = error.get("code")
        message = error.get("message")
        text = (
            " ".join(message.split())[:MAX_VENDOR_ERROR_LENGTH] if isinstance(message, str) else ""
        )
        return McpRpcError(
            text or "The MCP server returned an error.",
            rpc_code=code if isinstance(code, int) else None,
            rpc_data=error.get("data"),
            provider_key=self._provider_key,
            operation=operation,
            failure_disposition=IntegrationFailureDisposition.REJECTED,
        )

    def _unknown_outcome(
        self, policy: IntegrationRequestPolicy
    ) -> IntegrationFailureDisposition | None:
        if policy is IntegrationRequestPolicy.READ:
            return None
        return IntegrationFailureDisposition.AMBIGUOUS

    def _invalid_reply(
        self, operation: str, policy: IntegrationRequestPolicy
    ) -> IntegrationValidationError:
        return IntegrationValidationError(
            "The MCP server returned an invalid reply.",
            provider_key=self._provider_key,
            operation=operation,
            failure_disposition=self._unknown_outcome(policy),
        )

    def _too_large(
        self, operation: str, policy: IntegrationRequestPolicy
    ) -> IntegrationDownloadTooLargeError:
        return IntegrationDownloadTooLargeError(
            "The MCP server's reply exceeds the size limit.",
            provider_key=self._provider_key,
            operation=operation,
            failure_disposition=self._unknown_outcome(policy),
        )

    def _unavailable(
        self, operation: str, code: str, message: str
    ) -> IntegrationToolUnavailableError:
        return IntegrationToolUnavailableError(
            message,
            provider_key=self._provider_key,
            operation=operation,
            error_code=code,
            failure_disposition=IntegrationFailureDisposition.NOT_DISPATCHED,
        )
