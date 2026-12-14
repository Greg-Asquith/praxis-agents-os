# apps/api/integrations/google_drive/sheets/tools/get_spreadsheet.py

"""Gets a Google Sheets spreadsheet's sheets, their sizes, and its named ranges."""

from typing import Annotated

from pydantic import Field
from pydantic_ai import RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EGRESS_PROVIDER_QUERY,
    TOOL_POLICY_AUTO,
    RuntimeToolDefinition,
    ToolPresentation,
)

from ...tools.utils import DRIVE_BINDING, google_drive_available
from ..operations.get_spreadsheet import get_spreadsheet
from .schemas import SheetsSpreadsheetOutput
from .utils import (
    ACCOUNT_FIELD,
    RESULTS_FIELD,
    SPREADSHEET_FIELD,
    run_sheets_read,
    spreadsheet_target,
)


async def google_drive_get_spreadsheet(
    ctx: RunContext[RuntimeDeps],
    spreadsheet: Annotated[
        str,
        Field(
            min_length=1,
            max_length=2_000,
            description="A Google Sheets link (docs.google.com/spreadsheets/d/...) or its ID.",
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
    spreadsheet_id, linked_sheet_id = spreadsheet_target(spreadsheet)
    return await run_sheets_read(
        ctx,
        account=account,
        tool_name="google_drive_get_spreadsheet",
        operation="get_spreadsheet",
        spreadsheet_id=spreadsheet_id,
        read=lambda client: get_spreadsheet(
            client, spreadsheet_id=spreadsheet_id, linked_sheet_id=linked_sheet_id
        ),
    )


DEFINITION = RuntimeToolDefinition(
    name="google_drive_get_spreadsheet",
    function=google_drive_get_spreadsheet,
    description=(
        "Gets a Google Sheets spreadsheet's title, its sheets (tabs) with their sizes, and its "
        "named ranges, without cell values. Call it first to learn the sheet names for "
        "google_drive_read_spreadsheet_range. When the link names a tab, that sheet has linked=true."
    ),
    provider="google_drive",
    label="Get Google Sheets Spreadsheet",
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    default_policy=TOOL_POLICY_AUTO,
    takes_ctx=True,
    timeout=60,
    output_model=SheetsSpreadsheetOutput,
    integration_binding=DRIVE_BINDING,
    availability_check=google_drive_available,
    presentation=ToolPresentation(
        icon="google_sheets",
        running_label="Getting Google Sheets spreadsheet",
        completed_label="Got Google Sheets spreadsheet",
        failed_label="Couldn't Get Google Sheets Spreadsheet",
        arg_fields=(SPREADSHEET_FIELD, ACCOUNT_FIELD),
        result_fields=RESULTS_FIELD,
    ),
)
