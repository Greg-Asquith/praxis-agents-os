# apps/api/integrations/bigquery/tools/schemas.py

"""Typed BigQuery tool-result contracts."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from services.integrations.context.results import (
    IntegrationFanOutEntry,
    IntegrationFanOutOutput,
)


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BigQueryTableSummary(_StrictModel):
    table: str
    table_type: str
    description: str | None = None
    row_count: int | None = None
    last_synced_at: datetime


class BigQueryDatasetTables(_StrictModel):
    tables: list[BigQueryTableSummary]


class BigQueryDatasetTablesEntry(IntegrationFanOutEntry):
    data: BigQueryDatasetTables | None = None


class BigQueryListTablesOutput(IntegrationFanOutOutput):
    results: list[BigQueryDatasetTablesEntry]


class BigQuerySchemaField(_StrictModel):
    name: str
    type: str
    mode: str
    description: str | None = None


class BigQueryPartitioning(_StrictModel):
    type: str | None = None
    field: str | None = None
    require_partition_filter: bool = False


class BigQueryTableSchema(_StrictModel):
    table: str
    table_type: str
    description: str | None = None
    fields: list[BigQuerySchemaField]
    partitioning: BigQueryPartitioning
    clustering_fields: list[str]
    row_count: int | None = None
    size_bytes: int | None = None
    last_synced_at: datetime
    requires_partition_filter: bool


class BigQueryTableSchemaEntry(IntegrationFanOutEntry):
    data: BigQueryTableSchema | None = None


class BigQueryTableSchemaOutput(IntegrationFanOutOutput):
    results: list[BigQueryTableSchemaEntry]


class BigQueryQueryResult(_StrictModel):
    rows: list[dict[str, str | None]]
    total_rows: int
    truncated: bool
    total_bytes_processed: int
    cache_hit: bool
    row_filters_applied: bool


class BigQueryQueryEntry(IntegrationFanOutEntry):
    data: BigQueryQueryResult | None = None


class BigQueryRunQueryOutput(IntegrationFanOutOutput):
    results: list[BigQueryQueryEntry]
