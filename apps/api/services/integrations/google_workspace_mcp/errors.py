# apps/api/services/integrations/google_workspace_mcp/errors.py

"""Classifies Google Workspace MCP failures into stable recovery codes with fix text."""

import re

import httpx2

from core.exceptions.integration import (
    IntegrationAuthError,
    IntegrationError,
    IntegrationFailureDisposition,
    IntegrationPermissionError,
    IntegrationRateLimitError,
)
from services.integrations.http import retry_after_seconds
from services.integrations.mcp import McpCallResult, vendor_error_text

MCP_SERVICE_DISABLED = "mcp_service_disabled"
SCOPE_MISSING = "scope_missing"
QUOTA_DAILY = "quota_daily"
QUOTA_MINUTE = "quota_minute"
AGENT_CLIENT_REQUIRED = "agent_client_required"
RESTRICTED_BY_POLICY = "restricted_by_policy"
# Codes that discovery records as a degraded connection instead of failing.
GOOGLE_RECOVERY_CODES = frozenset(
    {
        MCP_SERVICE_DISABLED,
        SCOPE_MISSING,
        QUOTA_DAILY,
        QUOTA_MINUTE,
        AGENT_CLIENT_REQUIRED,
        RESTRICTED_BY_POLICY,
    }
)

_SERVICE_DISABLED = re.compile(r"has not been used in project .{1,200}? or it is disabled", re.S)
_SERVICE_NAME = re.compile(r"\b([a-z]+mcp\.googleapis\.com)\b")
_INSUFFICIENT_SCOPE = re.compile(r'error="insufficient_scope"')
_RESTRICTED = "restricted by DLP or grounding policies"
_DAILY_QUOTA = "Daily Free Requests"


def classify_google_response(
    response: httpx2.Response,
    *,
    provider_key: str,
    product: str,
    operation: str,
    after_refresh: bool,
) -> IntegrationError | None:
    """Returns the recovery error for a failed HTTP reply, or None to use the default mapping.

    `after_refresh` is true once the client has forced a token refresh. Google answers a
    client without the AI agent setting with a generic invalid token, so a 401 that
    follows a successful refresh names that setting instead of a revoked grant.
    """
    status = response.status_code
    context = {"provider_key": provider_key, "operation": operation}
    if status == 401:
        return _agent_client_required(product, context) if after_refresh else None
    text = _reply_text(response)
    if status == 429:
        if _DAILY_QUOTA not in text:
            # Per-minute limits go back to the shared retry policy, which backs off.
            return None
        return IntegrationRateLimitError(
            f"This deployment has used all of today's {product} requests that Google "
            "allows. The limit resets at midnight Pacific Time.",
            retry_after_seconds=retry_after_seconds(response),
            error_code=QUOTA_DAILY,
            failure_disposition=IntegrationFailureDisposition.REJECTED,
            **context,
        )
    if status == 403 and _INSUFFICIENT_SCOPE.search(response.headers.get("WWW-Authenticate", "")):
        return IntegrationPermissionError(
            f"{product} didn't grant the access this action needs. Reconnect {product} and "
            "allow everything it asks for.",
            error_code=SCOPE_MISSING,
            failure_disposition=IntegrationFailureDisposition.REJECTED,
            **context,
        )
    return _text_failure(text, product=product, context=context)


def classify_google_result(
    result: McpCallResult, *, provider_key: str, product: str, operation: str
) -> IntegrationError | None:
    """Returns the recovery error for an `isError` tool result, or None when unknown."""
    if not result.is_error:
        return None
    return _text_failure(
        vendor_error_text(result.content),
        product=product,
        context={"provider_key": provider_key, "operation": operation},
    )


def minute_quota_error(
    exc: IntegrationRateLimitError, *, provider_key: str, product: str, operation: str
) -> IntegrationRateLimitError:
    """Names a per-minute stop once the shared retries have given up."""
    return IntegrationRateLimitError(
        f"Google is limiting how fast Praxis can use {product}. Wait a minute, then try again.",
        retry_after_seconds=exc.retry_after_seconds,
        error_code=QUOTA_MINUTE,
        provider_key=provider_key,
        operation=operation,
        failure_disposition=exc.failure_disposition,
    )


def _text_failure(text: str, *, product: str, context: dict[str, str]) -> IntegrationError | None:
    if _SERVICE_DISABLED.search(text):
        service = _SERVICE_NAME.search(text)
        name = service.group(1) if service else f"the {product} MCP service"
        return IntegrationPermissionError(
            f"{product} isn't turned on for agents in this deployment's Google Cloud project. "
            f"An administrator needs to enable {name} there, then try again.",
            error_code=MCP_SERVICE_DISABLED,
            failure_disposition=IntegrationFailureDisposition.REJECTED,
            **context,
        )
    if _RESTRICTED in text:
        return IntegrationPermissionError(
            f"Your organisation's data protection policy stopped Google from returning this "
            f"{product} content.",
            error_code=RESTRICTED_BY_POLICY,
            failure_disposition=IntegrationFailureDisposition.REJECTED,
            **context,
        )
    return None


def _agent_client_required(product: str, context: dict[str, str]) -> IntegrationAuthError:
    return IntegrationAuthError(
        "Google requires an AI agent OAuth client. In Google Cloud, open the OAuth client "
        f"that {product} uses, select **Use this client for an AI-powered agent**, and save. "
        f"Then reconnect {product}.",
        error_code=AGENT_CLIENT_REQUIRED,
        failure_disposition=IntegrationFailureDisposition.REJECTED,
        **context,
    )


def _reply_text(response: httpx2.Response) -> str:
    try:
        message = response.json()
    except ValueError:
        return response.text[:4_096]
    if not isinstance(message, dict):
        return ""
    result = message.get("result")
    if isinstance(result, dict) and isinstance(result.get("content"), list):
        return vendor_error_text(result["content"])
    error = message.get("error")
    if isinstance(error, dict) and isinstance(error.get("message"), str):
        # Google's REST-style quota errors carry the metric name in the message.
        return error["message"][:4_096]
    return ""
