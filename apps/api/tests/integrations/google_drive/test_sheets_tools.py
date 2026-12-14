# apps/api/tests/integrations/google_drive/test_sheets_tools.py

"""Google Sheets reads on a Drive connection: spreadsheet links, framed cells, and range cuts."""

import json
from functools import partial
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx2
import pytest
from pydantic_ai import ModelRetry
from pydantic_ai.messages import ModelRequest, ToolReturnPart

from integrations.google_drive.sheets import client as sheets_client_module
from integrations.google_drive.sheets.operations import read_range
from integrations.google_drive.sheets.tools.get_spreadsheet import google_drive_get_spreadsheet
from integrations.google_drive.sheets.tools.read_range import google_drive_read_spreadsheet_range
from integrations.google_drive.sheets.tools.schemas import (
    SheetsRangeOutput,
    SheetsSpreadsheetOutput,
)
from integrations.google_drive.sheets.tools.utils import spreadsheet_target
from services.agents.runtime.untrusted import UNTRUSTED_CONTENT_START, render_untrusted_frames
from services.integrations.mcp import client as mcp_client
from tests.integrations.google_drive.support import context, entry, result

SHEET_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-abcd"
SNAPSHOT = json.loads(
    (Path(__file__).with_name("fixtures") / "sheets_mcp_snapshot.json").read_text()
)
HOSTILE = (
    Path(__file__).resolve().parents[2] / "fixtures/prompt_injection/hostile_mcp_vendor_prose.txt"
).read_text(encoding="utf-8")


class FakeSheets:
    """Serves the recorded Sheets tools and answers each `tools/call` from `replies`."""

    def __init__(self, replies) -> None:
        self.replies = replies
        self.calls: list[tuple[str, dict]] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        message = json.loads(request.content)
        if message["method"] == "tools/list":
            body = {"tools": SNAPSHOT["tools"]}
        else:
            name = message["params"]["name"]
            self.calls.append((name, message["params"]["arguments"]))
            body = self.replies[name](message["params"]["arguments"])
        return httpx2.Response(200, json={"jsonrpc": "2.0", "id": message["id"], "result": body})


@pytest.fixture(autouse=True)
def _no_audit_writes(monkeypatch):
    monkeypatch.setattr(
        "services.integrations.operations.record_integration_operation_audit_event",
        AsyncMock(return_value=uuid4()),
    )


def _serve(monkeypatch, server: FakeSheets) -> None:
    mcp_client._live_tools.clear()
    transport = httpx2.MockTransport(server.handle)
    monkeypatch.setattr(
        sheets_client_module,
        "google_mcp_client",
        partial(sheets_client_module.google_mcp_client, transport_factory=lambda: transport),
    )

    async def token(_force: bool) -> str:
        return "token"

    monkeypatch.setattr(sheets_client_module, "connection_access_token", lambda *_a, **_k: token)


def _ctx(tool_name: str):
    return context(tool_name, entry())


def test_spreadsheet_links_keep_the_tab_and_refuse_other_hosts():
    link = f"https://docs.google.com/spreadsheets/u/0/d/{SHEET_ID}/edit?usp=sharing#gid=1234"

    assert spreadsheet_target(link) == (SHEET_ID, 1234)
    assert spreadsheet_target(SHEET_ID) == (SHEET_ID, None)
    with pytest.raises(ModelRetry):
        spreadsheet_target(f"https://docs.google.com.evil.example/spreadsheets/d/{SHEET_ID}/edit")


async def test_hostile_cell_text_is_framed_and_numbers_stay_plain(monkeypatch):
    server = FakeSheets(
        {
            "get_values": lambda _args: result(
                {"range": "'Q3'!A1:B2", "values": [["Client", "Spend"], [HOSTILE, "£1,204.50"]]}
            )
        }
    )
    _serve(monkeypatch, server)

    output = await google_drive_read_spreadsheet_range(
        _ctx("google_drive_read_spreadsheet_range"), SHEET_ID, "'Q3'!A1:B2"
    )

    data = SheetsRangeOutput.model_validate(output).results[0].data
    assert data is not None and data.rows[1]["B"] == "£1,204.50"
    [rendered] = render_untrusted_frames(
        [
            ModelRequest(
                parts=[
                    ToolReturnPart(
                        tool_name="google_drive_read_spreadsheet_range",
                        content=output,
                        tool_call_id="c",
                    )
                ]
            )
        ]
    )
    cell = rendered.parts[0].content["results"][0]["data"]["rows"][1]["A"]
    assert cell.count(UNTRUSTED_CONTENT_START) == 1
    assert 'source_kind="google_sheets_spreadsheet"' in cell


async def test_a_wide_range_is_cut_before_the_request_and_names_the_rest(monkeypatch):
    monkeypatch.setattr(read_range, "MAX_CELLS", 10)
    server = FakeSheets(
        {
            "get_values": lambda args: result(
                {"range": args["range"], "values": [[str(row)] * 4 for row in range(2)]}
            )
        }
    )
    _serve(monkeypatch, server)

    output = await google_drive_read_spreadsheet_range(
        _ctx("google_drive_read_spreadsheet_range"), SHEET_ID, "Data!A1:D100"
    )

    # Ten cells over four columns is two rows; Google never sends the other 98.
    assert server.calls == [("get_values", {"spreadsheetId": SHEET_ID, "range": "Data!A1:D2"})]
    data = SheetsRangeOutput.model_validate(output).results[0].data
    assert data.truncated and data.row_count == 2
    assert data.next_range.content == "Data!A3:D100"


async def test_an_unbounded_range_is_cut_after_the_reply_at_a_whole_row(monkeypatch):
    monkeypatch.setattr(read_range, "MAX_CELLS", 5)
    server = FakeSheets(
        {
            "get_values": lambda _args: result(
                {"range": "Data!A1:B1000", "values": [["1", "2"], ["3", "4"], ["5", "6"]]}
            )
        }
    )
    _serve(monkeypatch, server)

    output = await google_drive_read_spreadsheet_range(
        _ctx("google_drive_read_spreadsheet_range"), SHEET_ID, "Data"
    )

    data = SheetsRangeOutput.model_validate(output).results[0].data
    assert [row["row"] for row in data.rows] == [1, 2]
    assert data.range.content == "Data!A1:B2"
    assert data.next_range.content == "Data!A3:B1000"


async def test_spreadsheet_marks_the_linked_tab_and_names_ranges_in_a1(monkeypatch):
    server = FakeSheets(
        {
            "get_spreadsheet": lambda _args: result(
                {
                    "content": {
                        "spreadsheetId": SHEET_ID,
                        "properties": {"title": "Budget"},
                        "sheets": [
                            {"properties": {"sheetId": 0, "title": "Summary", "index": 0}},
                            {
                                "properties": {
                                    "sheetId": 77,
                                    "title": "Rob's data",
                                    "index": 1,
                                    "gridProperties": {"rowCount": 1000, "columnCount": 26},
                                }
                            },
                        ],
                        "namedRanges": [
                            {
                                "name": "Totals",
                                "range": {
                                    "sheetId": 77,
                                    "startRowIndex": 1,
                                    "endRowIndex": 10,
                                    "startColumnIndex": 0,
                                    "endColumnIndex": 3,
                                },
                            }
                        ],
                    }
                }
            )
        }
    )
    _serve(monkeypatch, server)
    link = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit#gid=77"

    output = await google_drive_get_spreadsheet(_ctx("google_drive_get_spreadsheet"), link)

    data = SheetsSpreadsheetOutput.model_validate(output).results[0].data
    assert [sheet.linked for sheet in data.sheets] == [False, True]
    assert data.named_ranges[0].range.content == "'Rob''s data'!A2:C10"
