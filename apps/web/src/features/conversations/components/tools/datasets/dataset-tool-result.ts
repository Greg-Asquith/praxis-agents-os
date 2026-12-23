// apps/web/src/features/conversations/components/tools/datasets/dataset-tool-result.ts

import { parseResultPreview, type ResultPreview } from "@/components/tool-ui/result-preview"
import {
  isNonNegativeInteger,
  isRecord,
  isStringArray,
  optionalString,
  stringList,
  stringValue,
} from "@/lib/guards"

const DATASET_TOOL_NAMES = [
  "list_datasets",
  "load_dataset",
  "query_datasets",
  "save_dataset",
] as const

export type DatasetToolName = (typeof DATASET_TOOL_NAMES)[number]

type DatasetColumn = { name: string; type: string }

type DatasetListItem = {
  // Null when the column names came from untrusted content, so the list leaves them out.
  columnCount: number | null
  // True when the saved report stopped at a row limit or an account failed.
  incomplete: boolean
  name: string
  rowCount: number
  sizeBytes: number
  toolName: string
}

export type DatasetListResult = { datasets: DatasetListItem[]; kind: "list" }

export type StoredDatasetResult = {
  columnCount: number
  columns: DatasetColumn[]
  failedAccounts: { message: string | null; name: string }[]
  // Null for rows the agent saved, rather than rows from a File.
  fileName: string | null
  kind: "stored"
  name: string
  rowCount: number
  sampleRows: Record<string, unknown>[]
  sizeBytes: number
  uncalculatedCount: number
}

export type DatasetQueryResult = {
  columns: string[]
  datasets: string[]
  kind: "query"
  // Set when the transcript kept only the first rows of what the query returned.
  preview: ResultPreview | null
  rowCount: number
  rows: Record<string, unknown>[]
  truncated: boolean
}

export type DatasetToolResult = DatasetListResult | StoredDatasetResult | DatasetQueryResult

export function isDatasetToolName(name: string): name is DatasetToolName {
  return (DATASET_TOOL_NAMES as readonly string[]).includes(name)
}

/** Parses a dataset tool's result, or returns null so the generic row renders it. */
export function datasetToolResult(name: DatasetToolName, value: unknown): DatasetToolResult | null {
  const preview = parseResultPreview(value)
  const result = preview ? preview.data : value
  if (!isRecord(result)) return null
  if (name === "list_datasets") return listResult(result)
  if (name === "query_datasets") return queryResult(result, preview)
  const fileName = stringValue(result["file_name"])
  return name === "load_dataset" && fileName === null ? null : storedResult(result, fileName)
}

function listResult(result: Record<string, unknown>): DatasetListResult | null {
  if (!Array.isArray(result["datasets"])) return null
  const datasets: DatasetListItem[] = []
  for (const item of result["datasets"]) {
    if (!isRecord(item)) return null
    const name = stringValue(item["alias"])
    const toolName = stringValue(item["tool_name"])
    const { row_count: rowCount, size_bytes: sizeBytes } = item
    if (!name || !toolName || !isNonNegativeInteger(rowCount) || !isNonNegativeInteger(sizeBytes)) {
      return null
    }
    const columnCount = Array.isArray(item["columns"]) ? item["columns"].length : null
    const incomplete = item["incomplete"] === true
    datasets.push({ columnCount, incomplete, name, rowCount, sizeBytes, toolName })
  }
  return { datasets, kind: "list" }
}

function storedResult(
  result: Record<string, unknown>,
  fileName: string | null
): StoredDatasetResult | null {
  const name = stringValue(result["alias"])
  const { column_count: columnCount, row_count: rowCount, size_bytes: sizeBytes } = result
  if (
    !name ||
    !isNonNegativeInteger(columnCount) ||
    !isNonNegativeInteger(rowCount) ||
    !isNonNegativeInteger(sizeBytes)
  ) {
    return null
  }
  const uncalculated = result["uncalculated_count"]
  return {
    columnCount,
    columns: records(result["columns"]).flatMap((column) => {
      const columnName = stringValue(column["name"])
      return columnName ? [{ name: columnName, type: optionalString(column["type"]) ?? "" }] : []
    }),
    failedAccounts: records(result["errors"]).map((error) => ({
      message: stringValue(error["error_message"]),
      name:
        stringValue(error["display_name"]) ?? stringValue(error["external_id"]) ?? "One account",
    })),
    fileName,
    kind: "stored",
    name,
    rowCount,
    sampleRows: records(result["sample_rows"]),
    sizeBytes,
    uncalculatedCount: isNonNegativeInteger(uncalculated) ? uncalculated : 0,
  }
}

function queryResult(
  result: Record<string, unknown>,
  preview: ResultPreview | null
): DatasetQueryResult | null {
  const { columns, row_count: rowCount } = result
  if (!isStringArray(columns) || !isNonNegativeInteger(rowCount)) return null
  return {
    columns,
    datasets: stringList(result["datasets_used"]),
    kind: "query",
    preview,
    rowCount,
    rows: records(result["rows"]),
    truncated: result["truncated"] === true,
  }
}

function records(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value) ? value.filter(isRecord) : []
}
