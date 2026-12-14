# apps/api/tests/services/integrations/google_workspace_mcp/test_google_failures.py

"""Google MCP failures map to recovery codes, and only per-minute limits retry."""

import json
from collections.abc import Callable
from unittest.mock import AsyncMock

import httpx2
import pytest

from core.exceptions.integration import IntegrationAuthError, IntegrationRateLimitError
from services.integrations import http as integration_http
from services.integrations.google_workspace_mcp import (
    call_google_tool,
    classify_google_response,
    classify_google_result,
    google_mcp_client,
)
from services.integrations.mcp import McpCallResult, McpTool, McpToolPin, client as mcp_client

LIST_FILES = McpTool.model_validate(
    {
        "name": "list_recent_files",
        "description": "List recent files.",
        "inputSchema": {"type": "object"},
        "annotations": {"readOnlyHint": True},
    }
)
PIN = McpToolPin.from_tool(LIST_FILES, tool_name="example_list_recent_files")


def _error_result(text: str) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {"isError": True, "content": [{"type": "text", "text": text}]},
    }


# Bodies recorded from Google's live servers, plus its documented daily-quota message.
@pytest.mark.parametrize(
    ("response", "code"),
    [
        (
            httpx2.Response(
                403,
                json=_error_result(
                    "Drive MCP API has not been used in project 123 before or it is disabled. "
                    "Enable it by visiting https://console.developers.google.com/apis/api/"
                    "drivemcp.googleapis.com/overview?project=123 then retry."
                ),
            ),
            "mcp_service_disabled",
        ),
        (
            httpx2.Response(
                403,
                json=_error_result("Request had insufficient authentication scopes."),
                headers={
                    "WWW-Authenticate": 'Bearer realm="https://accounts.google.com/", '
                    'error="insufficient_scope", scope="https://www.googleapis.com/auth/drive.file"'
                },
            ),
            "scope_missing",
        ),
        (
            httpx2.Response(
                429,
                json={
                    "error": {
                        "code": 429,
                        "message": "Quota exceeded for quota metric 'Daily Free Requests' and "
                        "limit 'Daily Free Requests per day'.",
                    }
                },
            ),
            "quota_daily",
        ),
        (httpx2.Response(429, json={"error": {"code": 429, "message": "Rate limited."}}), None),
        (httpx2.Response(403, json=_error_result("The caller does not have permission")), None),
    ],
    ids=["service-disabled", "scope-missing", "daily-quota", "minute-quota", "unknown"],
)
def test_reply_maps_to_its_recovery_code(response, code):
    error = classify_google_response(
        response,
        provider_key="google_drive",
        product="Google Drive",
        operation="list_recent_files",
        after_refresh=False,
    )

    assert (error.error_code if error else None) == code


def test_restricted_event_result_maps_to_a_policy_code():
    result = McpCallResult.model_validate(
        _error_result(
            "Cannot complete request because one or more events are restricted by DLP or "
            "grounding policies."
        )["result"]
    )

    error = classify_google_result(
        result, provider_key="google_calendar", product="Google Calendar", operation="list_events"
    )

    assert error is not None and error.error_code == "restricted_by_policy"


def _client(handler: Callable[[dict], httpx2.Response], token=None):
    mcp_client._live_tools.clear()

    def route(request: httpx2.Request) -> httpx2.Response:
        message = json.loads(request.content)
        if message["method"] == "tools/list":
            body = {"tools": [LIST_FILES.model_dump(by_alias=True, exclude_none=True)]}
            return httpx2.Response(
                200, json={"jsonrpc": "2.0", "id": message["id"], "result": body}
            )
        return handler(message)

    async def fixed(_force: bool) -> str:
        return "token"

    return google_mcp_client(
        "drivemcp.example",
        token or fixed,
        provider_key="google_drive",
        product="Google Drive",
        connection_key="connection-1",
        pins=[PIN],
        transport_factory=lambda: httpx2.MockTransport(route),
    )


async def _call(client):
    return await call_google_tool(
        client,
        "list_recent_files",
        {},
        provider_key="google_drive",
        product="Google Drive",
        operation="list_recent_files",
    )


@pytest.mark.parametrize(
    ("message", "attempts", "code"),
    [
        ("Quota exceeded for quota metric 'Daily Free Requests'.", 1, "quota_daily"),
        ("Rate limited.", 3, "quota_minute"),
    ],
    ids=["daily", "per-minute"],
)
async def test_only_a_per_minute_stop_is_retried(monkeypatch, message, attempts, code):
    monkeypatch.setattr(integration_http.asyncio, "sleep", AsyncMock())
    calls = []

    def throttled(request_message):
        calls.append(request_message)
        return httpx2.Response(429, json={"error": {"code": 429, "message": message}})

    with pytest.raises(IntegrationRateLimitError) as caught:
        await _call(_client(throttled))

    assert caught.value.error_code == code
    assert len(calls) == attempts


async def test_invalid_token_after_a_refresh_names_the_agent_client_setting():
    forced = []

    async def refreshing(force: bool) -> str:
        forced.append(force)
        return "fresh" if force else "cached"

    with pytest.raises(IntegrationAuthError) as caught:
        await _call(_client(lambda _message: httpx2.Response(401), token=refreshing))

    assert forced.count(True) == 1
    assert caught.value.error_code == "agent_client_required"
    assert "Use this client for an AI-powered agent" in caught.value.user_message
