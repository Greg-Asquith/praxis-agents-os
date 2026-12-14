# apps/api/integrations/google_drive/sheets/operations/read_range.py

"""Reads one range of cell values, cut to a bounded number of cells."""

from typing import Any

from services.integrations.mcp import McpClient

from ..client import call_sheets_tool
from .ranges import A1Range, column_letters, parse_a1
from .utils import cell_value, invalid_reply, payload_object, spreadsheet_url, untrusted

MAX_CELLS = 5_000


async def read_range(client: McpClient, *, spreadsheet_id: str, range_text: str) -> dict[str, Any]:
    """Reads the range as rows keyed by column letter.

    A bounded range wider than the cap is cut before the request, so Google never sends
    the rest. Any other range is cut after the reply. Either way the result names the
    range it covers and the range to read next.
    """
    requested = parse_a1(range_text)
    sent = _capped(requested) if requested is not None else None
    payload = payload_object(
        await call_sheets_tool(
            client,
            "get_values",
            {"spreadsheetId": spreadsheet_id, "range": sent.a1() if sent else range_text},
            operation="read_range",
        ),
        operation="read_range",
    )
    values = payload.get("values", [])
    if not isinstance(values, list) or not all(isinstance(row, list) for row in values):
        raise invalid_reply("read_range")
    replied = parse_a1(payload["range"]) if isinstance(payload.get("range"), str) else None
    kept, row_cut = _kept_rows(values)
    first_row = replied.start_row if replied and replied.start_row else 1
    first_column = replied.start_column if replied and replied.start_column else 1
    width = max((len(row) for row in kept), default=0)
    columns = [column_letters(first_column + offset) for offset in range(width)]
    # The first row the result doesn't cover; Google leaves empty trailing rows out.
    if len(kept) < len(values):
        next_row = first_row + len(kept)
    elif sent is not None and sent != requested and sent.end_row is not None:
        next_row = sent.end_row + 1
    else:
        next_row = None
    return {
        "spreadsheet_id": spreadsheet_id,
        "web_url": spreadsheet_url(None, spreadsheet_id),
        "range": _covered(spreadsheet_id, replied, first_row, next_row),
        "columns": columns,
        "rows": [
            {
                "row": first_row + index,
                **{
                    columns[offset]: cell_value(spreadsheet_id, cell)
                    for offset, cell in enumerate(row)
                    if cell not in ("", None)
                },
            }
            for index, row in enumerate(kept)
        ],
        "row_count": len(kept),
        "cell_count": sum(len(row) for row in kept),
        "truncated": row_cut or next_row is not None,
        # A row cut across its columns has no A1 continuation the agent could ask for.
        "next_range": None
        if row_cut or next_row is None
        else _next_range(spreadsheet_id, requested, replied, next_row),
    }


def _capped(requested: A1Range) -> A1Range:
    width = requested.width
    if not requested.bounded or width is None or requested.start_row is None:
        return requested
    rows = max(1, MAX_CELLS // width)
    last = requested.start_row + rows - 1
    return (
        requested.rows(requested.start_row, last) if last < (requested.end_row or 0) else requested
    )


def _kept_rows(values: list[list[Any]]) -> tuple[list[list[Any]], bool]:
    """Keeps whole rows up to the cap; a first row wider than the cap is cut itself."""
    kept: list[list[Any]] = []
    cells = 0
    for row in values:
        if cells + len(row) > MAX_CELLS:
            if not kept:
                return [row[:MAX_CELLS]], True
            break
        kept.append(row)
        cells += len(row)
    return kept, False


def _covered(spreadsheet_id: str, replied: A1Range | None, first_row: int, next_row: int | None):
    if replied is None:
        return None
    covered = (
        replied
        if next_row is None or not replied.bounded
        else replied.rows(first_row, next_row - 1)
    )
    return untrusted(spreadsheet_id, covered.a1(), 400)


def _next_range(
    spreadsheet_id: str, requested: A1Range | None, replied: A1Range | None, next_row: int
):
    if replied is None or replied.start_column is None or replied.end_column is None:
        return None
    end = requested.end_row if requested and requested.end_row else replied.end_row
    if end is None or next_row > end:
        return None
    return untrusted(spreadsheet_id, replied.rows(next_row, end).a1(), 400)
