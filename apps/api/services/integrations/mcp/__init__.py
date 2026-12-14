# apps/api/services/integrations/mcp/__init__.py

"""Published seam for provider packages that call vendor-hosted MCP servers."""

from .client import DEFAULT_MAX_RESPONSE_BYTES, AccessTokenFn, McpClient
from .errors import McpRpcError, McpServerRequestRefusedError
from .pins import McpToolPin, drifted_pins, schema_hash
from .results import McpToolPayload, frame_vendor_prose, tool_result_payload, vendor_error_text
from .wire import McpCallResult, McpProtocol, McpTool

__all__ = [
    "DEFAULT_MAX_RESPONSE_BYTES",
    "AccessTokenFn",
    "McpCallResult",
    "McpClient",
    "McpProtocol",
    "McpRpcError",
    "McpServerRequestRefusedError",
    "McpTool",
    "McpToolPayload",
    "McpToolPin",
    "drifted_pins",
    "frame_vendor_prose",
    "schema_hash",
    "tool_result_payload",
    "vendor_error_text",
]
