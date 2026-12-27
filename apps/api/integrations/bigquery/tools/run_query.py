# apps/api/integrations/bigquery/tools/run_query.py

from collections.abc import Sequence
from typing import Annotated, Any

from pydantic import Field
from pydantic_ai import ModelRetry, RunContext

from core.exceptions.integration import IntegrationTimeoutError, IntegrationValidationError
from core.settings import settings
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EGRESS_PROVIDER_QUERY,
    RuntimeToolDefinition,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.integrations.account_reads.domain import AccountReadDeps
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.report_results import REPORT_RESULT_GUIDANCE
from services.integrations.table_scopes.domain import (
    TableCoordinate,
    TableNamespace,
    TableScopeEnforcementState,
    TableScopeRewriteError,
    TableScopeRule,
)
from services.integrations.table_scopes.load_enforcement_state import (
    load_table_scope_enforcement_state,
)

from ..operations.run_query import AllowedDataset, run_query
from ..settings import bigquery_settings
from .schemas import BigQueryRunQueryOutput
from .utils import (
    BIGQUERY_BINDING,
    active_bigquery_entries,
    bigquery_query_client,
    dataset_coordinates,
    dataset_location,
    query_labels,
    run_multi_context_query_with_audit,
)


async def bigquery_run_query(
    ctx: RunContext[RuntimeDeps],
    query: Annotated[
        str,
        Field(
            description=(
                "One GoogleSQL SELECT statement using fully qualified "
                "backticked `project.dataset.table` names."
            )
        ),
    ],
) -> dict[str, Any]:
    """Run exactly one bounded GoogleSQL SELECT within the active dataset boundary."""
    normalized = query.strip()
    if not normalized:
        raise ModelRetry("bigquery_run_query requires a GoogleSQL SELECT query.")
    entries = active_bigquery_entries(ctx)
    connection_ids = {entry.connection_id for entry in entries}
    if len(connection_ids) != 1:
        raise ModelRetry(
            "The active context contains BigQuery datasets from multiple connections. "
            "Ask the user to narrow it to one BigQuery connection."
        )
    allowed_datasets: dict[tuple[str, str], AllowedDataset] = {}
    for entry in entries:
        project_id, dataset_id = dataset_coordinates(entry)
        allowed_datasets[(project_id, dataset_id)] = AllowedDataset(
            project_id=project_id,
            dataset_id=dataset_id,
            location=dataset_location(entry),
        )
    from ..operations.scope_rewrite import BIGQUERY_TABLE_SCOPE_ADAPTER

    try:
        enforcement = await load_table_scope_enforcement_state(
            ctx.deps.db,
            connection_id=next(iter(connection_ids)),
            active_resource_ids=[entry.integration_resource_id for entry in entries],
            adapter=BIGQUERY_TABLE_SCOPE_ADAPTER,
        )
    except TableScopeRewriteError as exc:
        raise ModelRetry(str(exc)) from exc

    billing_project_id = ""

    async def execute():
        nonlocal billing_project_id
        client, billing_project_id = await bigquery_query_client(ctx, entries[0])
        try:
            if enforcement.rules:
                rewritten_query, query_parameters, permitted_tables = _apply_row_filters(
                    normalized,
                    billing_project_id=billing_project_id,
                    entries=entries,
                    enforcement=enforcement,
                )
            else:
                rewritten_query = normalized
                query_parameters = None
                permitted_tables = None
            return await run_query(
                client,
                query=rewritten_query,
                billing_project_id=billing_project_id,
                allowed_datasets=allowed_datasets,
                labels=query_labels(ctx),
                # A read for a Home widget or an Artifact has no run.
                request_id=ctx.tool_call_id
                if isinstance(ctx.deps, AccountReadDeps)
                else str(ctx.deps.run.id),
                max_bytes_billed=bigquery_settings.BIGQUERY_MAX_BYTES_BILLED,
                timeout_seconds=bigquery_settings.BIGQUERY_QUERY_TIMEOUT_SECONDS,
                query_parameters=query_parameters,
                permitted_tables=permitted_tables,
            )
        except (
            IntegrationTimeoutError,
            IntegrationValidationError,
            TableScopeRewriteError,
        ) as exc:
            provider_message = str(exc).partition(" | ")[0]
            raise ModelRetry(provider_message) from exc

    data = await run_multi_context_query_with_audit(
        ctx,
        entries,
        tool_name="bigquery_run_query",
        operation="run_query",
        execute=execute,
    )
    # One query covers every selected dataset, so the one result names the project that ran it.
    return {
        "results": [
            {
                "provider_key": "bigquery",
                "external_id": billing_project_id,
                "display_name": entries[0].connection_label or billing_project_id,
                "status": "success",
                "data": data,
                "error_code": None,
                "error_message": None,
            }
        ]
    }


def _apply_row_filters(
    query: str,
    *,
    billing_project_id: str,
    entries: Sequence[ResolvedContextEntry],
    enforcement: TableScopeEnforcementState,
) -> tuple[
    str,
    tuple[dict[str, object], ...],
    frozenset[tuple[str, str, str]],
]:
    # Keep sqlglot off the unchanged no-rule path.
    from services.integrations.table_scopes.rewrite import rewrite_table_scopes

    rules: dict[TableCoordinate, TableScopeRule] = {}
    for stored in enforcement.rules:
        project_id = str(stored.resource_metadata.get("project_id", "")).strip()
        dataset_id = str(stored.resource_metadata.get("dataset_id", "")).strip()
        if not project_id or not dataset_id:
            raise TableScopeRewriteError(
                "A row-filtered dataset is missing routing metadata. Refresh the connection."
            )
        coordinate = TableCoordinate(
            catalog=project_id,
            schema=dataset_id,
            table=stored.table_external_id,
        )
        rules[coordinate] = TableScopeRule(
            table=coordinate,
            column_name=stored.column_name,
            column_type=stored.column_type,
            allowed_values=stored.allowed_values,
        )

    permitted_tables: set[tuple[str, str, str]] = set()
    for entry in entries:
        project_id, dataset_id = dataset_coordinates(entry)
        for table_id in enforcement.permitted_table_ids_by_resource.get(
            entry.integration_resource_id, ()
        ):
            permitted_tables.add((project_id, dataset_id, table_id))

    from ..operations.scope_rewrite import BIGQUERY_TABLE_SCOPE_ADAPTER

    result = rewrite_table_scopes(
        query,
        default_namespace=TableNamespace(catalog=billing_project_id),
        rules=rules,
        adapter=BIGQUERY_TABLE_SCOPE_ADAPTER,
    )
    resolved = {(table.catalog, table.schema, table.table) for table in result.referenced_tables}
    outside_permitted = resolved - permitted_tables
    if outside_permitted:
        rendered = ", ".join(".".join(table) for table in sorted(outside_permitted))
        raise TableScopeRewriteError(
            "The query references a view or unknown table while row filters are active: "
            f"{rendered}. Use an available base table instead."
        )
    return (
        result.query,
        tuple(parameter.payload for parameter in result.parameters),
        frozenset(permitted_tables),
    )


DEFINITION = RuntimeToolDefinition(
    name="bigquery_run_query",
    function=bigquery_run_query,
    description=(
        "Run exactly one GoogleSQL SELECT query and retrieve every result page. Active BigQuery datasets define which "
        "tables and views that query may reference; the query is not repeated for each dataset. "
        "A view in an active dataset can be queried even when it reads tables in other datasets, "
        "but name only the view, not those tables. "
        "Use fully qualified backticked `project.dataset.table` names. Some tables may have "
        "operator-defined row filters, so results can contain a subset of the table's rows. "
        "Add SQL LIMIT only for a requested top-N or limited result. "
        "Call this tool directly for queries that may exceed the Code Mode script timeout."
    )
    + REPORT_RESULT_GUIDANCE,
    provider="bigquery",
    label="Run BigQuery Query",
    code_eligible=True,
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    takes_ctx=True,
    timeout=bigquery_settings.BIGQUERY_QUERY_TIMEOUT_SECONDS + 15,
    output_model=BigQueryRunQueryOutput,
    max_public_result_chars=settings.AGENT_STRUCTURED_RESULT_MAX_CHARS,
    preview_list_path="results.*.data.rows",
    integration_binding=BIGQUERY_BINDING,
    presentation=ToolPresentation(
        icon="bigquery",
        running_label="Running BigQuery Query",
        completed_label="Ran BigQuery Query",
        failed_label="Couldn't Run BigQuery Query",
        arg_fields=(
            ToolFieldPresentation(
                key="query",
                label="GoogleSQL Query",
                format="multiline",
                editable=True,
            ),
        ),
        result_fields=(ToolFieldPresentation(key="results", label="Results", format="list"),),
    ),
)
