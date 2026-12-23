# apps/api/services/agents/runtime/tools/datasets/save_dataset.py

"""Runtime tool that saves rows a script holds as a dataset of the current conversation."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from pydantic import Field
from pydantic_ai import ModelRetry, RunContext, ToolReturn

from core.exceptions.general import AppValidationError
from services.agents.runtime.code_mode.metadata import CODE_MODE_TAINT_SOURCES_METADATA_KEY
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
    SaveDatasetOutput,
    dataset_tool_error,
    saved_dataset_result,
)
from services.agents.runtime.tools.registry import runtime_tool
from services.datasets.create_dataset import create_dataset
from services.datasets.rows import extract_dataset_rows
from services.datasets.utils import merge_taint_sources


@runtime_tool(
    name="save_dataset",
    provider="core",
    label="Save Dataset",
    description=(
        "Save rows a script holds, or a whole report result such as one from Google Ads, Meta "
        "Ads, Analytics, or BigQuery, as a SQL table of this conversation named `alias`. Filter, "
        "total, and join it with `query_datasets`. Call it inside run_code, so the rows don't "
        "pass through your reply. A result with several accounts becomes one table with "
        "`_account_id`, `_account_name`, and `_currency_code` columns, and accounts that failed "
        "come back in `errors`. Saving to an alias in use replaces that table. A column that "
        "mixes numbers and text becomes text, so total it with `TRY_CAST(column AS DOUBLE)`. "
        "Datasets last for days, not forever, and don't appear in workspace Files."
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
    output_model=SaveDatasetOutput,
    max_public_result_chars=DATASET_PUBLIC_RESULT_MAX_CHARS,
    presentation=ToolPresentation(
        icon="database",
        running_label="Saving Dataset…",
        completed_label="Saved {row_count} Rows as {alias}",
        failed_label="Couldn't Save Dataset",
        arg_fields=(
            ToolFieldPresentation(key="alias", label="Name"),
            ToolFieldPresentation(key="list_name", label="List", secondary=True),
        ),
    ),
)
async def save_dataset(
    ctx: RunContext[RuntimeDeps],
    alias: Annotated[
        str,
        Field(
            min_length=1,
            max_length=64,
            description="SQL table name: lowercase letters, digits, and underscores.",
        ),
    ],
    data: Annotated[
        Any,
        Field(
            description="A list of row dictionaries, or a report result as its tool returned it."
        ),
    ],
    list_name: Annotated[
        str | None,
        Field(
            max_length=200,
            description=(
                "Dotted path to the rows, such as `results.0.data.rows`. Pass it only when `data` "
                "holds several lists."
            ),
        ),
    ] = None,
) -> dict[str, Any] | ToolReturn:
    """Saves records or a structured result as a dataset of the conversation."""
    # A tainted script may have copied untrusted text into any row, so its sources carry over.
    script_sources = (ctx.tool_call_metadata or {}).get(CODE_MODE_TAINT_SOURCES_METADATA_KEY, ())
    # A long report reaches a script as a description of the dataset it was saved to.
    if isinstance(data, dict) and data.get("dataset") is True and "dataset_id" in data:
        raise ModelRetry(
            f"This report is already saved as the dataset `{data.get('alias')}`. Read it with "
            "query_datasets instead of saving it again."
        )
    try:
        # Copying a long report takes long enough to hold up other requests.
        extracted = await asyncio.to_thread(extract_dataset_rows, data, list_name=list_name)
        created = await create_dataset(
            ctx.deps.db,
            workspace_id=ctx.deps.workspace.id,
            conversation_id=ctx.deps.conversation.id,
            run_id=ctx.deps.run.id,
            tool_call_id=ctx.tool_call_id,
            tool_name="save_dataset",
            rows=extracted.rows,
            alias=alias,
            taint_sources=merge_taint_sources(extracted.taint_sources, script_sources),
            metadata=extracted.kept_metadata,
        )
    except AppValidationError as exc:
        raise dataset_tool_error(ctx, exc) from exc
    return saved_dataset_result(
        ctx, created.dataset, sample_rows=created.sample_rows, errors=extracted.errors
    )
