# apps/api/integrations/google_drive/sheets/tools/schemas.py

"""Typed Google Sheets tool results."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from services.agents.runtime.untrusted import UntrustedNode
from services.integrations.context.results import IntegrationFanOutEntry, IntegrationFanOutOutput

from ..operations.read_range import MAX_CELLS

type SheetsCell = UntrustedNode | str | int | float | bool


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SheetsSheet(_StrictModel):
    sheet_id: int = Field(ge=0)
    title: UntrustedNode
    index: int | None = Field(ge=0)
    kind: Literal["grid", "chart", "data_source"]
    row_count: int | None = Field(ge=0)
    column_count: int | None = Field(ge=0)
    frozen_rows: int = Field(ge=0)
    hidden: bool
    # The sheet the person's link pointed at, from its `gid`.
    linked: bool


class SheetsNamedRange(_StrictModel):
    name: UntrustedNode
    range: UntrustedNode | None


class SheetsSpreadsheet(_StrictModel):
    spreadsheet_id: str = Field(max_length=128)
    title: UntrustedNode
    locale: str | None = Field(max_length=64)
    time_zone: str | None = Field(max_length=64)
    web_url: str = Field(max_length=2_000)
    sheets: list[SheetsSheet] = Field(max_length=200)
    sheets_truncated: bool
    named_ranges: list[SheetsNamedRange] = Field(max_length=100)
    named_ranges_truncated: bool


class SheetsRange(_StrictModel):
    spreadsheet_id: str = Field(max_length=128)
    web_url: str = Field(max_length=2_000)
    range: UntrustedNode | None
    columns: list[str] = Field(max_length=MAX_CELLS)
    # Each row has its sheet row number under `row` and its cells under column letters.
    rows: list[dict[str, SheetsCell]] = Field(max_length=MAX_CELLS)
    row_count: int = Field(ge=0, le=MAX_CELLS)
    cell_count: int = Field(ge=0, le=MAX_CELLS)
    truncated: bool
    next_range: UntrustedNode | None


class SheetsSpreadsheetEntry(IntegrationFanOutEntry):
    data: SheetsSpreadsheet | None = None


class SheetsSpreadsheetOutput(IntegrationFanOutOutput):
    results: list[SheetsSpreadsheetEntry]


class SheetsRangeEntry(IntegrationFanOutEntry):
    data: SheetsRange | None = None


class SheetsRangeOutput(IntegrationFanOutOutput):
    results: list[SheetsRangeEntry]
