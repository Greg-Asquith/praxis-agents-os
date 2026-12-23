# apps/api/services/agents/runtime/tools/datasets/utils.py

"""Output models, direct-call bounds, and untrusted-content handling shared by the dataset tools."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, Field
from pydantic_ai import ModelRetry, RunContext, ToolReturn
from pydantic_ai.exceptions import ToolFailedError
from pydantic_ai.messages import ToolReturnPart

from core.exceptions.general import AppValidationError
from core.settings import settings
from models.conversation_dataset import ConversationDataset
from services.agents.runtime.code_mode.metadata import (
    called_from_script,
    report_untrusted_sources,
)
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.structured_results import result_json
from services.agents.runtime.untrusted import UntrustedNode
from services.datasets.worker import DatasetQueryError

# A call can wait the timeout for a free worker or service instance, and then run for it again.
DATASET_TOOL_TIMEOUT = settings.AGENT_DATASET_TIMEOUT_SECONDS * 2 + 10.0
DATASET_PUBLIC_RESULT_MAX_CHARS = settings.AGENT_STRUCTURED_RESULT_MAX_CHARS
_SAVED_LISTS = ("columns", "sample_rows", "errors")
# Room for the fields an untrusted-content node adds around one list.
_NODE_CHARS = 400


class DatasetColumn(BaseModel):
    name: str
    type: str


class DatasetSummary(BaseModel):
    dataset_id: str
    alias: str
    tool_name: str
    row_count: int = Field(ge=0)
    size_bytes: int = Field(ge=0)
    columns: list[DatasetColumn] | None = None
    metadata: dict[str, Any] | None = None
    incomplete: bool
    tainted: bool
    created_at: str


class ListDatasetsOutput(BaseModel):
    datasets: list[DatasetSummary]
    total: int = Field(ge=0)


class SaveDatasetOutput(BaseModel):
    dataset_id: str
    alias: str
    row_count: int = Field(ge=0)
    size_bytes: int = Field(ge=0)
    column_count: int = Field(ge=0)
    columns: list[DatasetColumn] | UntrustedNode
    sample_rows: list[dict[str, Any]] | UntrustedNode
    errors: list[dict[str, Any]] | UntrustedNode
    tainted: bool


class LoadDatasetOutput(SaveDatasetOutput):
    file_id: str
    revision_id: str
    file_name: str | UntrustedNode
    uncalculated_count: int = Field(ge=0)


class QueryDatasetsOutput(BaseModel):
    columns: list[str] | UntrustedNode
    rows: list[dict[str, Any]] | UntrustedNode
    row_count: int = Field(ge=0)
    truncated: bool
    datasets_used: list[str]


def saved_dataset_result(
    ctx: RunContext[RuntimeDeps],
    dataset: ConversationDataset,
    *,
    sample_rows: list[dict[str, Any]],
    errors: list[dict[str, Any]],
    **fields: Any,
) -> dict[str, Any] | ToolReturn:
    """Describes a dataset a tool just saved."""
    result = {
        "dataset_id": str(dataset.id),
        "alias": dataset.alias,
        "row_count": dataset.row_count,
        "size_bytes": dataset.size_bytes,
        "column_count": len(dataset.schema_json),
        "columns": dataset.schema_json,
        "sample_rows": sample_rows,
        "errors": errors,
        "tainted": dataset.tainted,
        **fields,
    }
    fitted = fit_direct_result(ctx, result, _SAVED_LISTS)
    # A File's name is as untrusted as its rows.
    untrusted = (*_SAVED_LISTS, "file_name") if "file_name" in fields else _SAVED_LISTS
    return mark_untrusted_values(ctx, fitted, untrusted, dataset.taint_sources)


def fit_direct_result(
    ctx: RunContext[RuntimeDeps], result: dict[str, Any], keys: Sequence[str]
) -> dict[str, Any]:
    """Cuts the lists of a direct call's result to the leading items the model can receive.

    A script gets the result whole, within the sandbox value limit.
    """
    if called_from_script(ctx):
        return result
    fitted = result | {key: [] for key in keys}
    remaining = DATASET_PUBLIC_RESULT_MAX_CHARS - len(result_json(fitted)) - _NODE_CHARS * len(keys)
    for key in keys:
        for item in result[key]:
            # An untrusted list is JSON text inside JSON, which escapes every quote.
            remaining -= len(result_json(result_json(item)))
            if remaining < 0:
                break
            fitted[key].append(item)
    return fitted


def mark_untrusted_values(
    ctx: RunContext[RuntimeDeps],
    result: dict[str, Any],
    keys: Sequence[str],
    taint_sources: Sequence[Mapping[str, str]],
) -> dict[str, Any] | ToolReturn:
    """Marks the values of a result that were read from untrusted datasets.

    A script gets the plain values and becomes tainted. A direct call gets each
    value framed as untrusted content, and its transcript card gets the plain values.
    """
    if not taint_sources:
        return result
    if called_from_script(ctx):
        report_untrusted_sources(ctx, taint_sources)
        return result
    framed = {
        key: UntrustedNode(
            **taint_sources[0],
            content=value if isinstance(value := result[key], str) else result_json(value),
        ).model_dump(mode="json")
        for key in keys
    }
    return ToolReturn(return_value=result | framed, metadata={"public_result": result})


def dataset_tool_error(ctx: RunContext[RuntimeDeps], exc: AppValidationError) -> Exception:
    """Returns the error to raise for a refused dataset call.

    A refusal can quote cells and column names. When they come from untrusted
    content, a script becomes tainted and a direct call gets the message framed.
    """
    sources = exc.taint_sources if isinstance(exc, DatasetQueryError) else []
    if not sources:
        return ModelRetry(exc.message)
    if called_from_script(ctx):
        report_untrusted_sources(ctx, sources)
        return ModelRetry(exc.message)
    return ToolFailedError(
        ToolReturnPart(
            tool_name=ctx.tool_name,
            tool_call_id=ctx.tool_call_id,
            content=UntrustedNode(**sources[0], content=exc.message).model_dump(mode="json"),
            outcome="failed",
        )
    )
