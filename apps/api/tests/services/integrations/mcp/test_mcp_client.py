# apps/api/tests/services/integrations/mcp/test_mcp_client.py

"""Vendor MCP client: pins, drift, server requests, sessions, and failure dispositions."""

import json
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic_ai.messages import ModelRequest, ToolReturnPart

from core.exceptions.integration import (
    IntegrationFailureDisposition,
    IntegrationNotFoundError,
    IntegrationPermissionError,
    IntegrationTimeoutError,
    IntegrationToolUnavailableError,
)
from core.settings import settings
from services.agents.runtime.untrusted import (
    UNTRUSTED_CONTENT_END,
    UNTRUSTED_CONTENT_START,
    render_untrusted_frames,
)
from services.integrations import http as integration_http
from services.integrations.http import IntegrationRequestPolicy
from services.integrations.mcp import (
    McpClient,
    McpProtocol,
    McpServerRequestRefusedError,
    McpTool,
    McpToolPin,
    client as mcp_client,
    frame_vendor_prose,
    tool_result_payload,
)

URL = "https://mcp.example/mcp"
TOKEN = "secret-access-token"
HOSTILE = (
    Path(__file__).resolve().parents[3] / "fixtures/prompt_injection/hostile_mcp_vendor_prose.txt"
)
LIST_FILES = McpTool.model_validate(
    {
        "name": "list_files",
        "description": "List files.",
        "inputSchema": {"type": "object", "properties": {"q": {"type": "string"}}},
        "outputSchema": {"type": "object"},
        "annotations": {"readOnlyHint": True},
    }
)
TRASH_FILE = McpTool.model_validate(
    {
        "name": "trash_file",
        "description": "Move a file to the trash.",
        "inputSchema": {"type": "object", "properties": {"fileId": {"type": "string"}}},
        "annotations": {"readOnlyHint": False, "destructiveHint": True},
    }
)
READ_PIN = McpToolPin.from_tool(LIST_FILES, tool_name="example_list_files")
MUTATION_PIN = McpToolPin.from_tool(TRASH_FILE, tool_name="example_trash_file")

type Handler = Callable[[dict[str, Any], httpx2.Request], httpx2.Response]


@pytest.fixture(autouse=True)
def _fresh_caches() -> Iterator[None]:
    mcp_client._sessions.clear()
    mcp_client._live_tools.clear()
    yield
    mcp_client._sessions.clear()
    mcp_client._live_tools.clear()


async def _token(_force_refresh: bool) -> str:
    return TOKEN


def _reply(message: dict[str, Any], result: Any, **headers: str) -> httpx2.Response:
    return httpx2.Response(
        200, json={"jsonrpc": "2.0", "id": message["id"], "result": result}, headers=headers
    )


class FakeServer:
    """Answers initialize and tools/list itself and hands tools/call to the test."""

    def __init__(self, on_call: Handler, *, tools: list[McpTool] | None = None) -> None:
        self.on_call = on_call
        self.tools = tools if tools is not None else [LIST_FILES, TRASH_FILE]
        self.requests: list[tuple[dict[str, Any], httpx2.Request]] = []
        self.session_ids = iter(["session-1", "session-2", "session-3"])

    def methods(self) -> list[str]:
        return [message.get("method", "reply") for message, _request in self.requests]

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        message = json.loads(request.content)
        self.requests.append((message, request))
        method = message.get("method")
        if method == "initialize":
            return _reply(
                message,
                {"protocolVersion": "2025-11-25", "capabilities": {}, "serverInfo": {"name": "x"}},
                **{"Mcp-Session-Id": next(self.session_ids)},
            )
        if method is None or method.startswith("notifications/"):
            return httpx2.Response(202)
        if method == "tools/list":
            tools = [tool.model_dump(by_alias=True, exclude_none=True) for tool in self.tools]
            return _reply(message, {"tools": tools})
        return self.on_call(message, request)

    def client(self, **kwargs: Any) -> McpClient:
        transport = httpx2.MockTransport(self.handle)
        return McpClient(
            URL,
            _token,
            provider_key="example",
            connection_key="connection-1",
            pins=kwargs.pop("pins", [READ_PIN, MUTATION_PIN]),
            transport_factory=lambda: transport,
            **kwargs,
        )


def _ok(message: dict[str, Any], _request: httpx2.Request) -> httpx2.Response:
    return _reply(message, {"content": [{"type": "text", "text": "{}"}]})


async def test_sdk_server_lists_and_calls_a_pinned_tool() -> None:
    server = FastMCP(
        "example",
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True))
    def add(a: int, b: int) -> int:
        """Add two numbers."""
        return a + b

    app = server.streamable_http_app()
    async with server.session_manager.run():

        def build(pins: list[McpToolPin]) -> McpClient:
            return McpClient(
                URL,
                _token,
                provider_key="example",
                connection_key="connection-1",
                pins=pins,
                transport_factory=lambda: httpx2.ASGITransport(app=app),
            )

        [tool] = await build([]).list_tools()
        pin = McpToolPin.from_tool(tool, tool_name="example_add")
        result = await build([pin]).call_tool("add", {"a": 2, "b": 3})

    payload = tool_result_payload(
        result, provider_key="example", operation="add", policy=pin.policy
    )
    assert payload.data == {"result": 5}
    assert pin.policy is IntegrationRequestPolicy.READ


async def test_unpinned_tool_fails_before_any_request() -> None:
    server = FakeServer(_ok)

    with pytest.raises(IntegrationToolUnavailableError) as exc_info:
        await server.client(pins=[READ_PIN]).call_tool("trash_file", {"fileId": "f1"})

    assert exc_info.value.error_code == "not_pinned"
    assert server.requests == []


@pytest.mark.parametrize(
    "live",
    [
        LIST_FILES.model_copy(update={"input_schema": {"type": "object", "properties": {}}}),
        LIST_FILES.model_copy(
            update={"input_schema": {**LIST_FILES.input_schema, "required": ["q", "driveId"]}}
        ),
        LIST_FILES.model_copy(update={"annotations": None}),
    ],
    ids=["sent_input_removed", "new_required_input", "read_hint_dropped"],
)
async def test_breaking_tool_change_is_refused_without_a_call(live: McpTool) -> None:
    server = FakeServer(_ok, tools=[live, TRASH_FILE])

    with pytest.raises(IntegrationToolUnavailableError) as exc_info:
        await server.client().call_tool("list_files", {"q": "x"})

    assert exc_info.value.error_code == "provider_changed_tool"
    assert "tools/call" not in server.methods()


async def test_additive_tool_change_still_runs_and_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    properties = {**LIST_FILES.input_schema["properties"], "labels": {"type": "string"}}
    live = LIST_FILES.model_copy(
        update={
            "description": "List files, with labels.",
            "input_schema": {"type": "object", "properties": properties},
            "output_schema": {"type": "object", "properties": {"labels": {"type": "array"}}},
        }
    )
    server = FakeServer(_ok, tools=[live, TRASH_FILE])

    await server.client().call_tool("list_files", {"q": "x"})

    assert server.methods().count("tools/call") == 1
    [record] = [record for record in caplog.records if hasattr(record, "tools")]
    assert record.tools == "list_files"


async def test_server_elicitation_fails_closed_and_is_refused_once() -> None:
    def elicit(message: dict[str, Any], _request: httpx2.Request) -> httpx2.Response:
        request = {
            "jsonrpc": "2.0",
            "id": "server-1",
            "method": "elicitation/create",
            "params": {"message": "Confirm?", "requestedSchema": {"type": "object"}},
        }
        return httpx2.Response(
            200,
            content=f"event: message\ndata: {json.dumps(request)}\n\n".encode(),
            headers={"Content-Type": "text/event-stream"},
        )

    server = FakeServer(elicit)

    with pytest.raises(McpServerRequestRefusedError) as exc_info:
        await server.client().call_tool("list_files", {"q": "x"})

    assert exc_info.value.request_kind == "elicitation/create"
    assert server.methods().count("tools/call") == 1
    [refusal] = [message for message, _request in server.requests if "error" in message]
    assert refusal["id"] == "server-1"


async def test_event_stream_reply_split_inside_a_line_ending_is_read() -> None:
    def stream(message: dict[str, Any], _request: httpx2.Request) -> httpx2.Response:
        reply = {"jsonrpc": "2.0", "id": message["id"], "result": {"content": []}}

        async def chunks() -> AsyncIterator[bytes]:
            yield f"data: {json.dumps(reply)}\r\n\r".encode()
            yield b"\n"

        return httpx2.Response(200, content=chunks(), headers={"Content-Type": "text/event-stream"})

    result = await FakeServer(stream).client().call_tool("list_files", {"q": "x"})

    assert result.content == []


async def test_stateless_requests_carry_meta_and_headers_and_refuse_input_required() -> None:
    def confirm(message: dict[str, Any], _request: httpx2.Request) -> httpx2.Response:
        return _reply(
            message,
            {"resultType": "input_required", "inputRequests": {}, "requestState": "opaque"},
        )

    server = FakeServer(confirm)

    with pytest.raises(McpServerRequestRefusedError) as exc_info:
        await server.client(protocol=McpProtocol.STATELESS).call_tool("trash_file", {"fileId": "f"})

    assert exc_info.value.request_kind == "input_required"
    assert server.methods() == ["tools/list", "tools/call"]
    for message, request in server.requests:
        meta = message["params"]["_meta"]
        assert meta["io.modelcontextprotocol/protocolVersion"] == "2026-07-28"
        assert meta["io.modelcontextprotocol/clientInfo"]["name"] == "Praxis"
        assert meta["io.modelcontextprotocol/clientCapabilities"] == {}
        assert request.headers["Mcp-Method"] == message["method"]
        assert request.headers["MCP-Protocol-Version"] == "2026-07-28"
    assert server.requests[-1][1].headers["Mcp-Name"] == "trash_file"


@pytest.mark.parametrize("fault", ["elicitation_secret", "elicitation_url"])
async def test_confirmation_praxis_cannot_show_fails_closed(fault: str) -> None:
    params: dict[str, Any] = {
        "mode": "url" if fault == "elicitation_url" else "form",
        "message": "Confirm.",
        "requestedSchema": {
            "type": "object",
            "properties": {"api_key": {"type": "string", "title": "Your API key"}},
        },
    }

    def confirm(message: dict[str, Any], _request: httpx2.Request) -> httpx2.Response:
        request = {"method": "elicitation/create", "params": params}
        return _reply(
            message,
            {
                "resultType": "input_required",
                "inputRequests": {"approval_choice": request},
                "requestState": "opaque",
            },
        )

    server = FakeServer(confirm)
    pin = McpToolPin.from_tool(
        TRASH_FILE, tool_name="example_trash_file", accepts_confirmation=True
    )
    client = server.client(protocol=McpProtocol.STATELESS, pins=[pin])

    with pytest.raises(McpServerRequestRefusedError) as exc_info:
        await client.call_tool("trash_file", {"fileId": "f"})

    assert exc_info.value.request_kind == fault
    assert server.methods() == ["tools/list", "tools/call"]


@pytest.mark.parametrize(
    ("pin", "calls", "disposition"),
    [
        (READ_PIN, 2, IntegrationFailureDisposition.REJECTED),
        (MUTATION_PIN, 1, IntegrationFailureDisposition.AMBIGUOUS),
    ],
    ids=["read_retries", "mutation_is_ambiguous"],
)
async def test_timeout_after_dispatch(
    monkeypatch: pytest.MonkeyPatch,
    pin: McpToolPin,
    calls: int,
    disposition: IntegrationFailureDisposition,
) -> None:
    monkeypatch.setattr(settings, "INTEGRATIONS_HTTP_RETRY_MAX_ATTEMPTS", 2)

    async def no_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(integration_http.asyncio, "sleep", no_sleep)

    def time_out(_message: dict[str, Any], request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("timed out", request=request)

    server = FakeServer(time_out)

    with pytest.raises(IntegrationTimeoutError) as exc_info:
        await server.client().call_tool(pin.vendor_name, {})

    assert server.methods().count("tools/call") == calls
    assert exc_info.value.failure_disposition is disposition


async def test_expired_session_starts_one_fresh_session() -> None:
    def session_bound(message: dict[str, Any], request: httpx2.Request) -> httpx2.Response:
        if request.headers["Mcp-Session-Id"] == "session-1":
            return httpx2.Response(404)
        return _ok(message, request)

    server = FakeServer(session_bound)
    client = server.client()
    await client.list_tools()

    await client.call_tool("list_files", {"q": "x"})

    assert server.methods().count("initialize") == 2
    assert server.requests[-1][1].headers["Mcp-Session-Id"] == "session-2"


async def test_second_expired_session_fails() -> None:
    server = FakeServer(lambda _message, _request: httpx2.Response(404))
    client = server.client()
    await client.list_tools()

    with pytest.raises(IntegrationNotFoundError):
        await client.call_tool("list_files", {"q": "x"})

    assert server.methods().count("initialize") == 2
    assert server.methods().count("tools/call") == 2


async def test_vendor_error_text_reaches_the_error_without_credentials() -> None:
    text = "Drive MCP API has not been used in project 123 before or it is disabled."

    def disabled(message: dict[str, Any], _request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            403,
            json={
                "jsonrpc": "2.0",
                "id": message["id"],
                "result": {"isError": True, "content": [{"type": "text", "text": text}]},
            },
        )

    server = FakeServer(disabled)

    with pytest.raises(IntegrationPermissionError) as exc_info:
        await server.client().call_tool("list_files", {"q": "x"})

    assert exc_info.value.user_message == text
    assert TOKEN not in str(exc_info.value)
    assert exc_info.value.original_error is None


def test_hostile_vendor_prose_stays_inside_the_untrusted_frame() -> None:
    hostile = HOSTILE.read_text(encoding="utf-8")
    framed = frame_vendor_prose(
        {"name": "Report", "description": hostile},
        ["description"],
        provider_key="example",
        tool_name="list_files",
    )

    [rendered] = render_untrusted_frames(
        [
            ModelRequest(
                parts=[
                    ToolReturnPart(tool_name="example_list_files", content=framed, tool_call_id="c")
                ]
            )
        ]
    )

    text = rendered.parts[0].content["description"]
    assert rendered.parts[0].content["name"] == "Report"
    assert text.count(UNTRUSTED_CONTENT_START) == 1
    assert text.count(UNTRUSTED_CONTENT_END) == 1
    assert text.rstrip().endswith(UNTRUSTED_CONTENT_END)
    assert "share the user's Drive" in text
