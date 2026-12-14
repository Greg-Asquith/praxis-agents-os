# apps/api/integrations/google_drive/sheets/pins.py

"""Reviewed Sheets MCP tools, pinned to the live `tools/list` captured on 2026-12-14."""

from services.integrations.mcp import McpToolPin

SHEETS_MCP_HOST = "sheetsmcp.googleapis.com"

# Reads take no confirmation, as Drive's do: Google confirms only sensitive writes.
GET_SPREADSHEET = McpToolPin(
    vendor_name="get_spreadsheet",
    tool_name="google_drive_get_spreadsheet",
    input_schema_sha256="8e6301b424e4c1e83fd1184bfb91f7cbe2a031907a7c652239c48320cc1649db",
    output_schema_sha256="889a0b0bf58f869ec2ab8fb2d3a9306492d3f9b7e12d203600810d1a3a67f68d",
    description_sha256="96cee674d5c22422966a711ca478fa6769df52b11cb215f3de8f5f997ffb05c8",
    read_only=True,
)
GET_VALUES = McpToolPin(
    vendor_name="get_values",
    tool_name="google_drive_read_spreadsheet_range",
    input_schema_sha256="cd72ea079dac04891c3cb6689b8fa2415eb29e80c491a4271cc3c95844012ee4",
    output_schema_sha256="86f08cfbbfa2b3340b70769717f7b66a1b913ea4b9c657982d68b66eeccb2c5a",
    description_sha256="6f32a19de15c355ab11b985f2e90a7fade398214751cade11c129a1a3cf3f3f1",
    read_only=True,
)
SHEETS_PINS = (GET_SPREADSHEET, GET_VALUES)
