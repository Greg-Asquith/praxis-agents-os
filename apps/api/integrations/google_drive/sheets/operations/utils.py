# apps/api/integrations/google_drive/sheets/operations/utils.py

"""Validates Sheets MCP data and frames the text people outside the workspace can write."""

import re
from typing import Any
from urllib.parse import urlsplit

from core.exceptions.integration import IntegrationValidationError
from services.agents.runtime.untrusted import UntrustedNode

from ...client import PROVIDER_KEY

# Text with no letters can't carry an instruction, so numbers, dates, and amounts stay plain.
_PLAIN_CELL = re.compile(r"[\d\s.,:;%+\-()/$€£¥#*=<>]{0,64}")


def untrusted(spreadsheet_id: str, value: object, limit: int = 500) -> UntrustedNode:
    """Frames Sheets text with the spreadsheet it came from."""
    return UntrustedNode(
        source_kind="google_sheets_spreadsheet",
        source_ref=spreadsheet_id,
        content=value[:limit] if isinstance(value, str) else "",
    )


def cell_value(spreadsheet_id: str, value: object) -> UntrustedNode | str | int | float | bool:
    """Returns one cell: numbers and letterless text plain, any other text framed."""
    if isinstance(value, bool | int | float):
        return value
    if isinstance(value, str) and _PLAIN_CELL.fullmatch(value):
        return value
    # Google caps a cell at 50,000 characters, which the reply cap already bounds.
    return untrusted(spreadsheet_id, value if isinstance(value, str) else str(value), 50_000)


def invalid_reply(operation: str) -> IntegrationValidationError:
    return IntegrationValidationError(
        "Google Sheets returned data Praxis couldn't read.",
        provider_key=PROVIDER_KEY,
        operation=operation,
    )


def payload_object(data: Any, *, operation: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise invalid_reply(operation)
    return data


def spreadsheet_url(value: object, spreadsheet_id: str) -> str:
    """Returns Google's link when it points at this spreadsheet over HTTPS, else a built one."""
    built = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit"
    if not isinstance(value, str) or len(value) > 2_000:
        return built
    parts = urlsplit(value)
    if (
        parts.scheme != "https"
        or parts.hostname != "docs.google.com"
        or parts.username
        or f"/d/{spreadsheet_id}" not in parts.path
    ):
        return built
    return value
