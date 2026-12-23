# apps/api/services/agents/runtime/tools/datasets/list_datasets.py

"""Runtime tool that lists the datasets of the current conversation."""

from __future__ import annotations

from typing import Any

from pydantic_ai import RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EFFECT_SCOPE_INTERNAL,
    TOOL_EGRESS_NONE,
    TOOL_POLICY_AUTO,
    ToolPresentation,
)
from services.agents.runtime.tools.datasets.utils import DATASET_TOOL_TIMEOUT, ListDatasetsOutput
from services.agents.runtime.tools.registry import runtime_tool
from services.datasets.list_datasets import list_conversation_datasets
from services.datasets.utils import summarize_dataset


@runtime_tool(
    name="list_datasets",
    provider="core",
    label="List Datasets",
    description=(
        "List the datasets saved in this conversation, with each one's SQL table alias, source "
        "tool, row count, and columns. Check them before running a slow report again. "
        "`incomplete` means the report stopped at a row limit or an account failed, so say that "
        "totals from it are partial; `metadata` holds the failed accounts, flags, and totals "
        "that came beside the rows. A dataset of untrusted content lists no columns or "
        "metadata; run `DESCRIBE alias` with `query_datasets`."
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
    output_model=ListDatasetsOutput,
    presentation=ToolPresentation(
        icon="database",
        running_label="Listing Datasets…",
        completed_label="Listed {total} Datasets",
        failed_label="Couldn't List Datasets",
    ),
)
async def list_datasets(ctx: RunContext[RuntimeDeps]) -> dict[str, Any]:
    """Lists the conversation's unexpired datasets."""
    datasets = await list_conversation_datasets(
        ctx.deps.db,
        workspace_id=ctx.deps.workspace.id,
        conversation_id=ctx.deps.conversation.id,
    )
    return {
        "datasets": [summarize_dataset(dataset) for dataset in datasets],
        "total": len(datasets),
    }
