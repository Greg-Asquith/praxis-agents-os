# apps/api/services/agents/runtime/tools/datasets/query_datasets.py

"""Runtime tool that runs read-only SQL over the datasets of the current conversation."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field
from pydantic_ai import ModelRetry, RunContext, ToolReturn

from core.exceptions.general import AppValidationError
from core.settings import settings
from services.agents.runtime.code_mode.metadata import QUERY_DATASETS_TOOL_NAME
from services.agents.runtime.context import RuntimeDeps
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
    QueryDatasetsOutput,
    dataset_tool_error,
    fit_direct_result,
    mark_untrusted_values,
)
from services.agents.runtime.tools.registry import runtime_tool
from services.datasets.query_datasets import query_conversation_datasets

_RESULT_LISTS = ("columns", "rows")
_MAX_ROWS = settings.AGENT_DATASET_QUERY_MAX_ROWS
_DEFAULT_ROWS = min(1_000, _MAX_ROWS)


@runtime_tool(
    name=QUERY_DATASETS_TOOL_NAME,
    provider="core",
    label="Query Datasets",
    description=(
        "Run one read-only DuckDB SQL query (`SELECT`, `WITH`, `DESCRIBE`, or `SUMMARIZE`) over "
        "the datasets of this conversation. Name each dataset by its alias, and read nested "
        "fields with dots, such as `metrics.cost_micros`. Total a text column that holds numbers "
        "with `TRY_CAST(column AS DOUBLE)`, and cast a time that has a time zone to TIMESTAMP. A "
        f"query returns at most `limit` rows (default {_DEFAULT_ROWS:,}, maximum {_MAX_ROWS:,}) "
        "and sets `truncated` when it left rows out, so filter and aggregate in SQL and never "
        "total a truncated result."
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
    output_model=QueryDatasetsOutput,
    max_public_result_chars=DATASET_PUBLIC_RESULT_MAX_CHARS,
    preview_list_path="rows",
    presentation=ToolPresentation(
        icon="database",
        running_label="Querying Datasets…",
        completed_label="Returned {row_count} Rows",
        failed_label="Couldn't Query Datasets",
        arg_fields=(
            ToolFieldPresentation(key="sql", label="SQL", format="multiline"),
            ToolFieldPresentation(key="limit", label="Row Limit", format="number", secondary=True),
        ),
    ),
)
async def query_datasets(
    ctx: RunContext[RuntimeDeps],
    sql: Annotated[
        str,
        Field(min_length=1, max_length=20_000, description="One read-only DuckDB SQL query."),
    ],
    params: Annotated[
        list[Any] | dict[str, Any] | None,
        Field(description="Values for the query's `?` placeholders, or a dict for `$name` ones."),
    ] = None,
    limit: Annotated[
        int, Field(ge=1, le=_MAX_ROWS, description="Most rows to return.")
    ] = _DEFAULT_ROWS,
) -> dict[str, Any] | ToolReturn:
    """Runs one read-only query over the datasets of the conversation."""
    try:
        queried = await query_conversation_datasets(
            ctx.deps.db,
            workspace_id=ctx.deps.workspace.id,
            conversation_id=ctx.deps.conversation.id,
            sql=sql,
            params=params,
            limit=limit,
        )
    except AppValidationError as exc:
        raise dataset_tool_error(ctx, exc) from exc
    result = {
        "columns": queried.columns,
        "rows": queried.rows,
        "row_count": len(queried.rows),
        "truncated": queried.truncated,
        "datasets_used": queried.datasets_used,
    }
    result = fit_direct_result(ctx, result, _RESULT_LISTS)
    if len(result["rows"]) < len(queried.rows):
        if not result["rows"]:
            raise ModelRetry(
                "One result row is larger than a direct call may return. Select fewer columns, "
                "or run the query inside run_code."
            )
        result |= {"row_count": len(result["rows"]), "truncated": True}
    return mark_untrusted_values(ctx, result, _RESULT_LISTS, queried.taint_sources)
