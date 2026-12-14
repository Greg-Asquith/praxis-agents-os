# apps/api/services/integrations/google_workspace_mcp/__init__.py

"""Published seam for provider packages on Google's hosted Workspace MCP servers."""

from .client import call_google_tool, google_mcp_client
from .errors import (
    AGENT_CLIENT_REQUIRED,
    GOOGLE_RECOVERY_CODES,
    MCP_SERVICE_DISABLED,
    QUOTA_DAILY,
    QUOTA_MINUTE,
    RESTRICTED_BY_POLICY,
    SCOPE_MISSING,
    classify_google_response,
    classify_google_result,
)
from .health import check_google_connection

__all__ = [
    "AGENT_CLIENT_REQUIRED",
    "GOOGLE_RECOVERY_CODES",
    "MCP_SERVICE_DISABLED",
    "QUOTA_DAILY",
    "QUOTA_MINUTE",
    "RESTRICTED_BY_POLICY",
    "SCOPE_MISSING",
    "call_google_tool",
    "check_google_connection",
    "classify_google_response",
    "classify_google_result",
    "google_mcp_client",
]
