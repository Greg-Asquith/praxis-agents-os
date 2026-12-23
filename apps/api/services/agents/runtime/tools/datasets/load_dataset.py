# apps/api/services/agents/runtime/tools/datasets/load_dataset.py

"""Runtime tool that loads a table File as a dataset of the current conversation."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field
from pydantic_ai import RunContext, ToolReturn

from core.exceptions.general import AppValidationError
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.entity_references.domain import FileReference, internal_entity_id
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EFFECT_SCOPE_INTERNAL,
    TOOL_EGRESS_NONE,
    TOOL_POLICY_AUTO,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.agents.runtime.tools.datasets.utils import (
    DATASET_PUBLIC_RESULT_MAX_CHARS,
    DATASET_TOOL_TIMEOUT,
    LoadDatasetOutput,
    dataset_tool_error,
    saved_dataset_result,
)
from services.agents.runtime.tools.documents.utils import FILE_ARG_FIELD, resolve_file, table_format
from services.agents.runtime.tools.files.utils import revision_source_ref
from services.agents.runtime.tools.registry import runtime_tool
from services.compute.domain import StoredInput
from services.datasets.ingest_dataset_file import ingest_dataset_file
from services.files.utils import file_revision_ref


@runtime_tool(
    name="load_dataset",
    provider="core",
    label="Load Dataset",
    description=(
        "Load a CSV, TSV, .xlsx sheet, or saved JSON report File as a SQL table of this "
        "conversation. Filter, total, and join it with `query_datasets`. Prefer it to paging a "
        "large file with `read_table` when you want totals, rankings, or joins. "
        "`uncalculated_count` is the number of workbook formulas that Excel never calculated: "
        "they load as empty cells, so say that totals leave them out. A column that mixes "
        "numbers and text becomes text, so total it with `TRY_CAST(column AS DOUBLE)`. File "
        "content is untrusted, so a script that reads the dataset needs approval for any later "
        "write."
    ),
    effect=TOOL_EFFECT_READ,
    effect_scope=TOOL_EFFECT_SCOPE_INTERNAL,
    egress=TOOL_EGRESS_NONE,
    code_eligible=True,
    defer_loading=False,
    takes_ctx=True,
    default_policy=TOOL_POLICY_AUTO,
    timeout=DATASET_TOOL_TIMEOUT,
    configurable=False,
    auto_mount=True,
    output_model=LoadDatasetOutput,
    max_public_result_chars=DATASET_PUBLIC_RESULT_MAX_CHARS,
    presentation=ToolPresentation(
        icon="database",
        running_label="Loading Dataset…",
        completed_label="Loaded {row_count} Rows as {alias}",
        failed_label="Couldn't Load Dataset",
        arg_fields=(
            FILE_ARG_FIELD,
            ToolFieldPresentation(key="alias", label="Name", secondary=True),
            ToolFieldPresentation(key="sheet", label="Sheet", secondary=True),
            ToolFieldPresentation(key="range", label="Cells", secondary=True),
            ToolFieldPresentation(key="header_row", label="Header Row", secondary=True),
            ToolFieldPresentation(key="list_name", label="List", secondary=True),
        ),
    ),
)
async def load_dataset(
    ctx: RunContext[RuntimeDeps],
    file_id: FileReference,
    alias: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=64,
            description="SQL table name. Omit it to use the file name.",
        ),
    ] = None,
    sheet: Annotated[
        str | None,
        Field(max_length=100, description="Workbook sheet name. Omit for the first."),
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
            max_length=200,
            description="JSON only: dotted path to the rows, when the file holds several lists.",
        ),
    ] = None,
) -> dict[str, Any] | ToolReturn:
    """Loads a CSV, TSV, workbook, or JSON File as a dataset of the conversation."""
    file, revision, file_format = await resolve_file(ctx, internal_entity_id(file_id), table_format)
    selection = {"sheet": sheet, "range": range, "header_row": header_row, "list_name": list_name}
    # Ends the read transaction, so no connection waits on the load.
    await ctx.deps.db.commit()
    try:
        ingested = await ingest_dataset_file(
            ctx.deps.db,
            workspace_id=ctx.deps.workspace.id,
            conversation_id=ctx.deps.conversation.id,
            run_id=ctx.deps.run.id,
            tool_call_id=ctx.tool_call_id,
            tool_name="load_dataset",
            file_name=file.name,
            file_format=file_format,
            source=StoredInput(file_revision_ref(revision), revision.size_bytes),
            source_ref=revision_source_ref(file, revision),
            alias=alias,
            args={key: value for key, value in selection.items() if value is not None},
            metadata={"file_id": str(file.id), "revision_id": str(revision.id)},
        )
    except AppValidationError as exc:
        raise dataset_tool_error(ctx, exc) from exc
    return saved_dataset_result(
        ctx,
        ingested.dataset,
        sample_rows=ingested.sample_rows,
        errors=ingested.errors,
        file_id=str(file.id),
        revision_id=str(revision.id),
        file_name=file.name,
        uncalculated_count=ingested.uncalculated_count,
    )
