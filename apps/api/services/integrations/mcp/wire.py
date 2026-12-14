# apps/api/services/integrations/mcp/wire.py

"""The few MCP message shapes the client parses.

Kept local instead of reusing `mcp.types`: the SDK is moving to snake_case
models, and these fields only need the wire names.
"""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

LATEST_SESSION_PROTOCOL = "2025-11-25"
SESSION_PROTOCOLS = frozenset({"2024-11-05", "2025-03-26", "2025-06-18", LATEST_SESSION_PROTOCOL})
STATELESS_PROTOCOL = "2026-07-28"
META_PROTOCOL_VERSION = "io.modelcontextprotocol/protocolVersion"
META_CLIENT_INFO = "io.modelcontextprotocol/clientInfo"
META_CLIENT_CAPABILITIES = "io.modelcontextprotocol/clientCapabilities"


class McpProtocol(StrEnum):
    """How the client talks to one server."""

    SESSION = "session"
    STATELESS = "stateless"


class McpToolAnnotations(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    read_only_hint: bool | None = Field(default=None, alias="readOnlyHint")
    destructive_hint: bool | None = Field(default=None, alias="destructiveHint")
    idempotent_hint: bool | None = Field(default=None, alias="idempotentHint")


class McpTool(BaseModel):
    """One entry of a `tools/list` result."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    name: str
    description: str | None = None
    input_schema: dict[str, Any] = Field(alias="inputSchema")
    output_schema: dict[str, Any] | None = Field(default=None, alias="outputSchema")
    annotations: McpToolAnnotations | None = None


class McpCallResult(BaseModel):
    """A `tools/call` result, including the stateless `input_required` form."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    content: list[dict[str, Any]] = Field(default_factory=list)
    structured_content: Any = Field(default=None, alias="structuredContent")
    is_error: bool = Field(default=False, alias="isError")
    result_type: str | None = Field(default=None, alias="resultType")
    input_requests: dict[str, Any] | None = Field(default=None, alias="inputRequests")
    request_state: str | None = Field(default=None, alias="requestState")
