# apps/api/integrations/google_drive/sheets/tools/read_range.py

"""Reads one range of cells from a Google Sheets spreadsheet."""

from typing import Annotated

from pydantic import Field
from pydantic_ai import ModelRetry, RunContext

from core.exceptions.integration import (
    IntegrationDownloadTooLargeError,
    IntegrationReportTooLargeError,
)
from core.settings import settings
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EGRESS_PROVIDER_QUERY,
    TOOL_POLICY_AUTO,
    RuntimeToolDefinition,
    ToolFieldPresentation,
    ToolPresentation,
)

from ...client import PROVIDER_KEY
from ...tools.utils import DRIVE_BINDING, google_drive_available
from ..operations.read_range import MAX_CELLS, read_range
from .schemas import SheetsRangeOutput
from .utils import (
    ACCOUNT_FIELD,
    RESULTS_FIELD,
    SPREADSHEET_FIELD,
    run_sheets_read,
    spreadsheet_target,
)


async def google_drive_read_spreadsheet_range(
    ctx: RunContext[RuntimeDeps],
    spreadsheet: Annotated[
        str,
        Field(
            min_length=1,
            max_length=2_000,
            description="A Google Sheets link (docs.google.com/spreadsheets/d/...) or its ID.",
        ),
    ],
    range: Annotated[
        str,
        Field(
            min_length=1,
            max_length=400,
            description=(
                "The cells in A1 notation with the sheet name, such as 'Sheet1!A1:F200', "
                "'Q3 Results'!A:D, or a named range. A sheet name alone reads the whole sheet."
            ),
        ),
    ],
    account: Annotated[
        str | None,
        Field(
            max_length=320,
            description="The Google account's email address. Needed only when several are "
            "selected.",
        ),
    ] = None,
) -> dict:
    spreadsheet_id, _ = spreadsheet_target(spreadsheet)

    async def read(client):
        try:
            return await read_range(client, spreadsheet_id=spreadsheet_id, range_text=range)
        except IntegrationDownloadTooLargeError:
            # The context runner keeps only this error type, so the agent gets a retry.
            raise IntegrationReportTooLargeError(
                "That range holds too much data for one read. Ask for fewer rows or columns, "
                "such as 'Sheet1!A1:F500'.",
                provider_key=PROVIDER_KEY,
                operation="read_range",
            ) from None

    try:
        return await run_sheets_read(
            ctx,
            account=account,
            tool_name="google_drive_read_spreadsheet_range",
            operation="read_range",
            spreadsheet_id=spreadsheet_id,
            read=read,
        )
    except IntegrationReportTooLargeError as exc:
        raise ModelRetry(exc.user_message) from None


DEFINITION = RuntimeToolDefinition(
    name="google_drive_read_spreadsheet_range",
    function=google_drive_read_spreadsheet_range,
    description=(
        f"Reads up to {MAX_CELLS:,} cells from one range of a Google Sheets spreadsheet, as "
        "Google shows them (formatted values, not formulas). Each row carries its sheet row "
        "number under row and its cells under column letters; empty cells are left out. "
        "When truncated is true, read next_range for the rest."
    ),
    provider="google_drive",
    label="Read Google Sheets Range",
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    default_policy=TOOL_POLICY_AUTO,
    takes_ctx=True,
    timeout=60,
    output_model=SheetsRangeOutput,
    max_public_result_chars=settings.AGENT_STRUCTURED_RESULT_MAX_CHARS,
    preview_list_path="results.*.data.rows",
    integration_binding=DRIVE_BINDING,
    availability_check=google_drive_available,
    presentation=ToolPresentation(
        icon="google_sheets",
        running_label="Reading Google Sheets range",
        completed_label="Read Google Sheets range",
        failed_label="Couldn't Read Google Sheets Range",
        arg_fields=(
            SPREADSHEET_FIELD,
            ToolFieldPresentation(key="range", label="Range"),
            ACCOUNT_FIELD,
        ),
        result_fields=RESULTS_FIELD,
    ),
)
