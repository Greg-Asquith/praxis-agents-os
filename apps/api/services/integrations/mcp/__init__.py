# apps/api/services/integrations/mcp/__init__.py

"""Published seam for provider packages that call vendor-hosted MCP servers."""

from services.agents.vendor_confirmation import VendorConfirmationAnswer

from .client import DEFAULT_MAX_RESPONSE_BYTES, AccessTokenFn, McpClient
from .confirmations import (
    VendorConfirmationForm,
    VendorConfirmationRequiredError,
    vendor_confirmation_answer,
    vendor_confirmation_audit_fields,
    with_vendor_confirmation,
)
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
    "VendorConfirmationAnswer",
    "VendorConfirmationForm",
    "VendorConfirmationRequiredError",
    "drifted_pins",
    "frame_vendor_prose",
    "schema_hash",
    "tool_result_payload",
    "vendor_confirmation_answer",
    "vendor_confirmation_audit_fields",
    "vendor_error_text",
    "with_vendor_confirmation",
]
