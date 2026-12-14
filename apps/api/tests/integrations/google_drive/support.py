# apps/api/tests/integrations/google_drive/support.py

"""A Drive MCP server built from the recorded `tools/list`, plus tool contexts."""

import json
from collections.abc import Callable
from contextlib import nullcontext
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import httpx2

from integrations.google_drive import client as drive_client_module
from services.integrations.context.domain import ResolvedActiveContext, ResolvedContextEntry
from services.integrations.google_workspace_mcp import health
from services.integrations.mcp import client as mcp_client

ACCOUNT = "dana@example.com"
SNAPSHOT = json.loads((Path(__file__).with_name("fixtures") / "mcp_snapshot.json").read_text())

type ToolReply = dict[str, Any] | httpx2.Response


def result(structured: dict[str, Any]) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(structured)}],
        "structuredContent": structured,
    }


class FakeDrive:
    """Serves the pinned tools and answers each `tools/call` from `replies`."""

    def __init__(self, replies: dict[str, Callable[[dict[str, Any]], ToolReply]]) -> None:
        self.replies = replies
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.methods: list[str] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        message = json.loads(request.content)
        self.methods.append(message["method"])
        if message["method"] == "tools/list":
            body: Any = {"tools": SNAPSHOT["tools"]}
        elif message["method"] == "server/discover":
            body = {"serverInfo": {"name": "StatelessServer"}}
        else:
            name = message["params"]["name"]
            self.calls.append((name, message["params"]["arguments"]))
            reply = self.replies[name](message["params"]["arguments"])
            if isinstance(reply, httpx2.Response):
                return reply
            body = reply
        return httpx2.Response(200, json={"jsonrpc": "2.0", "id": message["id"], "result": body})


def serve(monkeypatch, server: FakeDrive) -> None:
    """Routes every Drive MCP client to `server` and clears the process-local caches."""
    mcp_client._live_tools.clear()
    health._checked.clear()
    transport = httpx2.MockTransport(server.handle)
    monkeypatch.setattr(
        drive_client_module,
        "google_mcp_client",
        partial(drive_client_module.google_mcp_client, transport_factory=lambda: transport),
    )


def fixed_client(_ctx, entry, *, max_response_bytes=drive_client_module.MAX_REPLY_BYTES):
    async def token(_force: bool) -> str:
        return "token"

    return drive_client_module.drive_mcp_client(
        token, connection_key=str(entry.connection_id), max_response_bytes=max_response_bytes
    )


def entry(account: str = ACCOUNT, *, write_allowed: bool = False) -> ResolvedContextEntry:
    return ResolvedContextEntry(
        integration_resource_id=uuid4(),
        provider_key="google_drive",
        resource_type="google_drive_account",
        external_id=account,
        display_name=account,
        connection_id=uuid4(),
        connection_label="Google Drive",
        connection_status="active",
        write_allowed=write_allowed,
    )


def context(tool_name: str, *entries: ResolvedContextEntry):
    return SimpleNamespace(
        deps=SimpleNamespace(
            active_context=ResolvedActiveContext(entries=entries),
            db=SimpleNamespace(begin_nested=nullcontext),
            user=SimpleNamespace(id=uuid4()),
            workspace=SimpleNamespace(id=uuid4()),
            agent=SimpleNamespace(id=uuid4(), name="Drive agent"),
            run=SimpleNamespace(id=uuid4(), user_id=uuid4()),
            conversation=SimpleNamespace(id=uuid4()),
        ),
        tool_name=tool_name,
        tool_call_id="call-1",
        tool_call_approved=False,
        tool_call_metadata=None,
    )
