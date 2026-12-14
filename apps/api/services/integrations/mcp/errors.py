# apps/api/services/integrations/mcp/errors.py

"""Typed failures for vendor MCP servers."""

from typing import Any

from core.exceptions.integration import IntegrationValidationError


class McpRpcError(IntegrationValidationError):
    """A JSON-RPC error the server returned in place of a result."""

    def __init__(self, message: str, *, rpc_code: int | None, rpc_data: Any = None, **kwargs: Any):
        super().__init__(message, **kwargs)
        self.rpc_code = rpc_code
        self.rpc_data = rpc_data


class McpServerRequestRefusedError(IntegrationValidationError):
    """The server asked the client for something Praxis never provides, so the call failed."""

    def __init__(
        self,
        message: str,
        *,
        request_kind: str,
        request_id: str | int | None = None,
        **kwargs: Any,
    ):
        super().__init__(message, **kwargs)
        self.request_kind = request_kind
        self.request_id = request_id
