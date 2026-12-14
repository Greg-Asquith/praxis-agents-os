# apps/api/services/integrations/google_workspace_mcp/client.py

"""Builds the shared MCP client for one Google Workspace product and calls its tools."""

from collections.abc import Callable, Sequence
from typing import Any

import httpx2

from core.exceptions.integration import IntegrationRateLimitError
from services.integrations.http import IntegrationRequestPolicy
from services.integrations.mcp import (
    DEFAULT_MAX_RESPONSE_BYTES,
    AccessTokenFn,
    McpClient,
    McpProtocol,
    McpToolPin,
    VendorConfirmationAnswer,
    tool_result_payload,
)

from .errors import classify_google_response, classify_google_result, minute_quota_error


def google_mcp_client(
    host: str,
    access_token: AccessTokenFn,
    *,
    provider_key: str,
    product: str,
    connection_key: str,
    pins: Sequence[McpToolPin],
    transport_factory: Callable[[], httpx2.AsyncBaseTransport] | None = None,
    max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
) -> McpClient:
    """Creates a client for `https://HOST/mcp/v1` in the stateless protocol.

    `/mcp/v1` keeps the tools Google wants confirmed, and Google builds each form's title
    from the client name, so it reads "Allow Praxis to use ...".
    """
    refreshed = False

    async def token(force: bool) -> str:
        nonlocal refreshed
        value = await access_token(force)
        refreshed = refreshed or force
        return value

    return McpClient(
        f"https://{host}/mcp/v1",
        token,
        provider_key=provider_key,
        connection_key=connection_key,
        pins=pins,
        protocol=McpProtocol.STATELESS,
        client_name="Praxis",
        max_response_bytes=max_response_bytes,
        transport_factory=transport_factory,
        response_error_mapper=lambda response, operation: classify_google_response(
            response,
            provider_key=provider_key,
            product=product,
            operation=operation,
            after_refresh=refreshed,
        ),
    )


async def call_google_tool(
    client: McpClient,
    vendor_name: str,
    arguments: dict[str, Any],
    *,
    provider_key: str,
    product: str,
    operation: str,
    policy: IntegrationRequestPolicy = IntegrationRequestPolicy.READ,
    answer: VendorConfirmationAnswer | None = None,
) -> Any:
    """Calls one pinned tool and returns its structured data.

    Failed calls count toward Google's daily cap, so an `isError` result is classified and
    raised, never retried. With `answer`, repeats a call Google asked the person to confirm.
    """
    try:
        result = await client.call_tool(vendor_name, arguments, operation=operation, answer=answer)
    except IntegrationRateLimitError as exc:
        if exc.error_code is not None:
            raise
        raise minute_quota_error(
            exc, provider_key=provider_key, product=product, operation=operation
        ) from None
    failure = classify_google_result(
        result, provider_key=provider_key, product=product, operation=operation
    )
    if failure is not None:
        raise failure
    return tool_result_payload(
        result,
        provider_key=provider_key,
        operation=operation,
        policy=policy,
    ).data
