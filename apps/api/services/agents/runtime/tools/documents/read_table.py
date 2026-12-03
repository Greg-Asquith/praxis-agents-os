# apps/api/services/agents/runtime/tools/documents/read_table.py

"""Runtime tool for reading rows from workbooks, CSV files, and saved results."""

from typing import Annotated, Any

from pydantic import Field
from pydantic_ai import ModelRetry, RunContext, ToolReturn

from core.settings import settings
from models.files import File, FileRevision
from services.agents.runtime.code_mode.metadata import called_from_script
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.entity_references.domain import FileReference, internal_entity_id
from services.agents.runtime.structured_results import result_json
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.agents.runtime.tools.documents.utils import (
    DOCUMENT_TOOL_TIMEOUT,
    FILE_ARG_FIELD,
    OFFICE_EXTENSIONS,
    file_result,
    load_file,
    read_args,
    run_worker,
)
from services.agents.runtime.tools.registry import runtime_tool
from services.documents.reading import DEFAULT_TABLE_ROWS, MAX_TABLE_ROWS

_TABLE_EXTENSIONS = {".csv": "csv", ".tsv": "tsv", ".json": "json"}
# The transcript copy of a script's read: one direct page plus headroom for the File fields.
_MAX_PUBLIC_RESULT_CHARS = settings.DOCUMENT_TOOLS_READ_MAX_CHARS + 4_000
# Room under the sandbox value limit for the File fields, which can hold a long name.
_SCRIPT_PAGE_HEADROOM_BYTES = 16 * 1024


@runtime_tool(
    name="read_table",
    provider="core",
    label="Read Table",
    code_eligible=True,
    description=(
        "Read rows as records from an .xlsx sheet, a CSV file, or a saved tool result. For a "
        "saved result, pass the file_reference from its preview and list_name from its lists. "
        "Returns columns, rows as dictionaries, and total_rows. Numbers stay numbers; text "
        "comes back as untrusted-content nodes. A workbook formula Excel never calculated "
        "comes back as None and its cell is listed in uncalculated_cells; don't treat it as "
        "zero. When a sheet's table starts below a title or notes, pass header_row: the "
        "absolute row number read_workbook showed for the column names. Workbook reads return "
        "header_row and data_start_row. When next_offset is present, call again with offset "
        f"set to it. A direct call returns up to {MAX_TABLE_ROWS:,} rows. Inside run_code, omit "
        "limit: one call returns every row that fits the sandbox value limit, which holds most "
        "saved reports whole. Compute totals there from every row, never from a preview."
    ),
    effect=TOOL_EFFECT_READ,
    takes_ctx=True,
    timeout=DOCUMENT_TOOL_TIMEOUT,
    configurable=False,
    auto_mount=True,
    max_public_result_chars=_MAX_PUBLIC_RESULT_CHARS,
    presentation=ToolPresentation(
        icon="file",
        running_label="Reading a Table",
        completed_label="Read {total_rows} Rows",
        failed_label="Couldn't Read the Table",
        arg_fields=(
            FILE_ARG_FIELD,
            ToolFieldPresentation(key="sheet", label="Sheet", secondary=True),
            ToolFieldPresentation(key="header_row", label="Header Row", secondary=True),
            ToolFieldPresentation(key="list_name", label="List", secondary=True),
        ),
    ),
)
async def read_table(
    ctx: RunContext[RuntimeDeps],
    file_id: FileReference,
    sheet: Annotated[
        str | None, Field(max_length=100, description="Workbook sheet name. Omit for the first.")
    ] = None,
    range: Annotated[
        str | None,
        Field(
            max_length=40,
            description=(
                "Workbook cells in A1 notation. Its first non-empty row is the header unless "
                "header_row is given."
            ),
        ),
    ] = None,
    header_row: Annotated[
        int | None,
        Field(
            ge=1,
            description=(
                "Workbook only: the absolute row number holding the column names. Rows above "
                "it are skipped."
            ),
        ),
    ] = None,
    list_name: Annotated[
        str | None,
        Field(
            max_length=200, description="For a saved result, the name of one entry in its lists."
        ),
    ] = None,
    offset: Annotated[int, Field(ge=0, description="Rows to skip after the header.")] = 0,
    limit: Annotated[
        int | None,
        Field(
            ge=1,
            description=(
                f"Most rows to return. A direct call returns {DEFAULT_TABLE_ROWS} by default and "
                f"{MAX_TABLE_ROWS:,} at most. Omit it inside run_code."
            ),
        ),
    ] = None,
):
    """Read one page of rows from a table-shaped File."""
    file, revision, document_format, data = await load_file(
        ctx, internal_entity_id(file_id), _table_format
    )
    in_script = called_from_script(ctx)
    args = read_args(file, revision, sheet=sheet, range=range, header_row=header_row, offset=offset)
    if in_script:
        # The model never reads a script's page, so the sandbox value limit bounds it instead.
        del args["max_chars"]
        page_bytes = settings.AGENT_CODE_MODE_VALUE_MAX_BYTES - _SCRIPT_PAGE_HEADROOM_BYTES
        args |= {"max_bytes": page_bytes, "limit": limit}
    else:
        args["limit"] = min(limit or DEFAULT_TABLE_ROWS, MAX_TABLE_ROWS)
    if document_format == "json":
        args |= {"list_name": list_name, "retained": _is_retained_result(file, revision)}
    result = await run_worker("read_table", document_format=document_format, data=data, args=args)
    value = file_result(file, revision, result.value)
    if not in_script or len(result_json(value)) <= settings.DOCUMENT_TOOLS_READ_MAX_CHARS:
        return value
    return ToolReturn(return_value=value, metadata={"public_result": _transcript_copy(value)})


def _transcript_copy(value: dict[str, Any]) -> dict[str, Any]:
    """Cuts a script's page to the leading rows one direct read would show."""
    budget = settings.DOCUMENT_TOOLS_READ_MAX_CHARS - len(result_json({**value, "rows": []}))
    if budget < 0:
        # Columns or cell lists alone pass a direct page, so the transcript keeps the File fields.
        kept = ("file_id", "revision_id", "name", "total_rows")
        return {key: value[key] for key in kept} | {"columns": [], "rows": []}
    shown = []
    for row in value["rows"]:
        budget -= len(result_json(row)) + 1
        if budget < 0:
            break
        shown.append(row)
    return {**value, "rows": shown}


def _table_format(file: File) -> str:
    extension = (file.extension or "").lower()
    if OFFICE_EXTENSIONS.get(extension) == "xlsx":
        return "xlsx"
    if extension in _TABLE_EXTENSIONS:
        return _TABLE_EXTENSIONS[extension]
    raise ModelRetry("read_table reads .xlsx, CSV, TSV, and saved result files.")


def _is_retained_result(file: File, revision: FileRevision) -> bool:
    # Only the revision the runtime saved holds server-framed nodes; later revisions are edits.
    return bool(file.is_tool_result) and revision.revision_number == 1
