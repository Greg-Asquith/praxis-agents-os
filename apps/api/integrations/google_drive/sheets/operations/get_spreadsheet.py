# apps/api/integrations/google_drive/sheets/operations/get_spreadsheet.py

"""Gets a spreadsheet's title, its sheets with their sizes, and its named ranges."""

from typing import Any

from services.integrations.mcp import McpClient

from ..client import call_sheets_tool
from .ranges import A1Range, quoted_sheet
from .utils import invalid_reply, payload_object, spreadsheet_url, untrusted

MAX_SHEETS = 200
MAX_NAMED_RANGES = 100
# Only the properties this tool returns, so a large spreadsheet's reply stays small.
_FIELDS = [
    "spreadsheetId",
    "spreadsheetUrl",
    "properties.title",
    "properties.locale",
    "properties.timeZone",
    "sheets.properties.sheetId",
    "sheets.properties.title",
    "sheets.properties.index",
    "sheets.properties.sheetType",
    "sheets.properties.hidden",
    "sheets.properties.gridProperties.rowCount",
    "sheets.properties.gridProperties.columnCount",
    "sheets.properties.gridProperties.frozenRowCount",
    "namedRanges.name",
    "namedRanges.range",
]
_SHEET_KINDS = {"GRID": "grid", "OBJECT": "chart", "DATA_SOURCE": "data_source"}


async def get_spreadsheet(
    client: McpClient, *, spreadsheet_id: str, linked_sheet_id: int | None = None
) -> dict[str, Any]:
    content = payload_object(
        payload_object(
            await call_sheets_tool(
                client,
                "get_spreadsheet",
                {"spreadsheetId": spreadsheet_id, "fields": _FIELDS},
                operation="get_spreadsheet",
            ),
            operation="get_spreadsheet",
        ).get("content"),
        operation="get_spreadsheet",
    )
    if content.get("spreadsheetId") not in (None, spreadsheet_id):
        raise invalid_reply("get_spreadsheet")
    properties = content.get("properties")
    properties = properties if isinstance(properties, dict) else {}
    raw_sheets = _list(content.get("sheets"))
    sheets = [
        sheet
        for raw in raw_sheets[:MAX_SHEETS]
        if (sheet := _sheet(raw, spreadsheet_id, linked_sheet_id)) is not None
    ]
    titles = {sheet["sheet_id"]: sheet["title"].content for sheet in sheets}
    raw_named = _list(content.get("namedRanges"))
    named_ranges = [
        named
        for raw in raw_named[:MAX_NAMED_RANGES]
        if (named := _named_range(raw, spreadsheet_id, titles)) is not None
    ]
    return {
        "spreadsheet_id": spreadsheet_id,
        "title": untrusted(spreadsheet_id, properties.get("title")),
        "locale": _short(properties.get("locale")),
        "time_zone": _short(properties.get("timeZone")),
        "web_url": spreadsheet_url(content.get("spreadsheetUrl"), spreadsheet_id),
        "sheets": sheets,
        "sheets_truncated": len(raw_sheets) > MAX_SHEETS,
        "named_ranges": named_ranges,
        "named_ranges_truncated": len(raw_named) > MAX_NAMED_RANGES,
    }


def _sheet(raw: Any, spreadsheet_id: str, linked_sheet_id: int | None) -> dict[str, Any] | None:
    properties = raw.get("properties") if isinstance(raw, dict) else None
    if not isinstance(properties, dict):
        return None
    sheet_id = properties.get("sheetId", 0)
    title = properties.get("title")
    if not _count(sheet_id) or not isinstance(title, str):
        return None
    grid = properties.get("gridProperties")
    grid = grid if isinstance(grid, dict) else {}
    return {
        "sheet_id": sheet_id,
        "title": untrusted(spreadsheet_id, title, 100),
        "index": properties.get("index") if _count(properties.get("index")) else None,
        "kind": _SHEET_KINDS.get(properties.get("sheetType", "GRID"), "grid"),
        "row_count": grid.get("rowCount") if _count(grid.get("rowCount")) else None,
        "column_count": grid.get("columnCount") if _count(grid.get("columnCount")) else None,
        "frozen_rows": grid.get("frozenRowCount") if _count(grid.get("frozenRowCount")) else 0,
        "hidden": properties.get("hidden") is True,
        "linked": linked_sheet_id is not None and sheet_id == linked_sheet_id,
    }


def _named_range(raw: Any, spreadsheet_id: str, titles: dict[int, str]) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("name"), str):
        return None
    grid = raw.get("range")
    a1 = _grid_a1(grid, titles) if isinstance(grid, dict) else None
    return {
        "name": untrusted(spreadsheet_id, raw["name"], 250),
        "range": untrusted(spreadsheet_id, a1, 400) if a1 else None,
    }


def _grid_a1(grid: dict[str, Any], titles: dict[int, str]) -> str | None:
    """Converts Google's zero-based, end-exclusive grid range to A1 on its sheet."""
    title = titles.get(grid.get("sheetId", 0))
    if title is None:
        return None
    bounds = [grid.get(key) for key in ("startColumnIndex", "startRowIndex")]
    ends = [grid.get(key) for key in ("endColumnIndex", "endRowIndex")]
    if not all(value is None or _count(value) for value in (*bounds, *ends)):
        return None
    start_column, start_row = ((value or 0) + 1 for value in bounds)
    end_column, end_row = ends
    columns = end_column is not None
    rows = end_row is not None
    if not columns and not rows:
        return quoted_sheet(title)
    return A1Range(
        quoted_sheet(title),
        start_column if columns else None,
        start_row if rows else None,
        end_column,
        end_row,
    ).a1()


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 10_000_000


def _short(value: Any) -> str | None:
    return value[:64] if isinstance(value, str) and value else None
