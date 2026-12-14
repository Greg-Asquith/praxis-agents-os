# apps/api/services/integrations/mcp/pins.py

"""Pinned vendor tools and the drift comparison against a live `tools/list`."""

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from services.integrations.http import IntegrationRequestPolicy

from .wire import McpTool


def schema_hash(value: Any) -> str:
    """SHA-256 of canonical JSON, the form every pin hash uses."""
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


@dataclass(frozen=True)
class McpToolPin:
    """One reviewed vendor tool that a Praxis tool may call."""

    vendor_name: str
    tool_name: str
    input_schema_sha256: str
    output_schema_sha256: str
    description_sha256: str
    read_only: bool
    # Only these pins declare form elicitation, so only they can get a vendor confirmation.
    accepts_confirmation: bool = False

    @property
    def policy(self) -> IntegrationRequestPolicy:
        # idempotentHint never upgrades a pin: only reads retry.
        if self.read_only:
            return IntegrationRequestPolicy.READ
        return IntegrationRequestPolicy.MUTATION

    @classmethod
    def from_tool(
        cls, tool: McpTool, *, tool_name: str, accepts_confirmation: bool = False
    ) -> "McpToolPin":
        """Pins a live tool as it is now; the read-only flag comes from its annotations."""
        return cls(
            vendor_name=tool.name,
            tool_name=tool_name,
            input_schema_sha256=schema_hash(tool.input_schema),
            output_schema_sha256=schema_hash(tool.output_schema),
            description_sha256=schema_hash(tool.description),
            read_only=bool(tool.annotations and tool.annotations.read_only_hint),
            accepts_confirmation=accepts_confirmation,
        )


def drifted_pins(pins: Iterable[McpToolPin], live_tools: Iterable[McpTool]) -> frozenset[str]:
    """Vendor names of pins that a live tool list no longer matches."""
    live = {tool.name: tool for tool in live_tools}
    return frozenset(
        pin.vendor_name for pin in pins if not _matches(pin, live.get(pin.vendor_name))
    )


def _matches(pin: McpToolPin, tool: McpTool | None) -> bool:
    if tool is None:
        return False
    # Annotations only disable: a read pin needs the hint, a mutation pin ignores it.
    if pin.read_only and not (tool.annotations and tool.annotations.read_only_hint is True):
        return False
    return (
        schema_hash(tool.input_schema) == pin.input_schema_sha256
        and schema_hash(tool.output_schema) == pin.output_schema_sha256
        and schema_hash(tool.description) == pin.description_sha256
    )
