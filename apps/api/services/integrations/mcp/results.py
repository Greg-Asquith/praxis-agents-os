# apps/api/services/integrations/mcp/results.py

"""Turns a vendor `tools/call` result into data a wrapper can validate."""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from core.exceptions.integration import (
    IntegrationFailureDisposition,
    IntegrationValidationError,
)
from services.agents.runtime.untrusted import UntrustedNode
from services.integrations.http import IntegrationRequestPolicy

from .wire import McpCallResult

MAX_VENDOR_ERROR_LENGTH = 1_000
MAX_VENDOR_PROSE_LENGTH = 4_096


@dataclass(frozen=True)
class McpToolPayload:
    """Parsed tool data plus any media parts the caller asked to keep."""

    data: Any
    media_parts: tuple[dict[str, Any], ...] = ()
    dropped_part_types: tuple[str, ...] = field(default=())


def tool_result_payload(
    result: McpCallResult,
    *,
    provider_key: str,
    operation: str,
    policy: IntegrationRequestPolicy,
    keep_part_types: Iterable[str] = (),
) -> McpToolPayload:
    """Returns structured content, else JSON from the first text part; `isError` raises."""
    if result.is_error:
        raise IntegrationValidationError(
            vendor_error_text(result.content) or "The provider reported that the tool failed.",
            provider_key=provider_key,
            operation=operation,
            failure_disposition=IntegrationFailureDisposition.REJECTED,
        )
    keep = frozenset(keep_part_types)
    media = tuple(part for part in result.content if part.get("type") in keep)
    dropped = tuple(
        sorted(
            {
                str(part.get("type"))
                for part in result.content
                if part.get("type") in {"image", "audio"} and part.get("type") not in keep
            }
        )
    )
    if result.structured_content is not None:
        return McpToolPayload(result.structured_content, media, dropped)
    text = next((part.get("text") for part in result.content if part.get("type") == "text"), None)
    if text is None:
        return McpToolPayload(None, media, dropped)
    try:
        return McpToolPayload(json.loads(text), media, dropped)
    except ValueError as exc:
        raise IntegrationValidationError(
            "The provider returned a tool result that isn't JSON.",
            provider_key=provider_key,
            operation=operation,
            failure_disposition=(
                None
                if policy is IntegrationRequestPolicy.READ
                else IntegrationFailureDisposition.AMBIGUOUS
            ),
        ) from exc


def vendor_error_text(content: Sequence[Any]) -> str:
    """The text parts of a result's content, bounded and on one line, for error messages."""
    text = " ".join(
        part["text"]
        for part in content
        if isinstance(part, dict)
        and part.get("type") == "text"
        and isinstance(part.get("text"), str)
    )
    return " ".join(text.split())[:MAX_VENDOR_ERROR_LENGTH]


def frame_vendor_prose(
    payload: Mapping[str, Any],
    fields: Iterable[str],
    *,
    provider_key: str,
    tool_name: str,
    max_length: int = MAX_VENDOR_PROSE_LENGTH,
) -> dict[str, Any]:
    """Copies a payload with the named string fields framed as untrusted vendor content."""
    framed = dict(payload)
    for name in fields:
        value = framed.get(name)
        if isinstance(value, str):
            framed[name] = UntrustedNode(
                source_kind=f"{provider_key}_mcp",
                source_ref=f"{tool_name}:{name}",
                content=value[:max_length],
            )
    return framed
