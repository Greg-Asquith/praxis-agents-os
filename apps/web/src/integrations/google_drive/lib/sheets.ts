// apps/web/src/integrations/google_drive/lib/sheets.ts

import { safeHttpUrl } from "@/components/tool-ui/field-resolution"
import { nodeText } from "@/components/tool-ui/untrusted-node"
import type { DataRow } from "@/components/ui/data-table-model"
import { isNonNegativeInteger, isRecord } from "@/lib/guards"

const SHEET_KINDS = new Set(["grid", "chart", "data_source"])
const COLUMN = /^[A-Z]{1,3}$/

export type SheetsSheet = {
  columnCount: number | null
  frozenRows: number
  hidden: boolean
  kind: string
  linked: boolean
  rowCount: number | null
  title: string
}

export type SheetsSpreadsheet = {
  locale: string | null
  namedRanges: { name: string; range: string | null }[]
  namedRangesTruncated: boolean
  sheets: SheetsSheet[]
  sheetsTruncated: boolean
  timeZone: string | null
  title: string
  webUrl: string | null
}

export type SheetsRange = {
  columns: string[]
  nextRange: string | null
  range: string | null
  rowCount: number
  rows: DataRow[]
  truncated: boolean
  webUrl: string | null
}

function nullableCount(value: unknown): number | null | undefined {
  if (value === null) return null
  return isNonNegativeInteger(value) ? value : undefined
}

function nullableText(value: unknown): string | null | undefined {
  if (value === null) return null
  return typeof value === "string" ? value : (nodeText(value) ?? undefined)
}

function sheet(value: unknown): SheetsSheet | null {
  if (
    !isRecord(value) ||
    typeof value["kind"] !== "string" ||
    !SHEET_KINDS.has(value["kind"]) ||
    typeof value["hidden"] !== "boolean" ||
    typeof value["linked"] !== "boolean" ||
    !isNonNegativeInteger(value["frozen_rows"])
  )
    return null
  const title = nodeText(value["title"])
  const rowCount = nullableCount(value["row_count"])
  const columnCount = nullableCount(value["column_count"])
  if (title === null || rowCount === undefined || columnCount === undefined) return null
  return {
    columnCount,
    frozenRows: value["frozen_rows"],
    hidden: value["hidden"],
    kind: value["kind"],
    linked: value["linked"],
    rowCount,
    title,
  }
}

function namedRange(value: unknown): SheetsSpreadsheet["namedRanges"][number] | null {
  if (!isRecord(value)) return null
  const name = nodeText(value["name"])
  const range = nullableText(value["range"])
  return name === null || range === undefined ? null : { name, range }
}

function all<T>(value: unknown, parse: (item: unknown) => T | null): T[] | null {
  if (!Array.isArray(value)) return null
  const items = value.map(parse)
  return items.some((item) => item === null) ? null : items.filter((item) => item !== null)
}

export function parseSheetsSpreadsheet(value: unknown): SheetsSpreadsheet | null {
  if (
    !isRecord(value) ||
    typeof value["sheets_truncated"] !== "boolean" ||
    typeof value["named_ranges_truncated"] !== "boolean"
  )
    return null
  const title = nodeText(value["title"])
  const locale = nullableText(value["locale"])
  const timeZone = nullableText(value["time_zone"])
  const sheets = all(value["sheets"], sheet)
  const namedRanges = all(value["named_ranges"], namedRange)
  if (title === null || locale === undefined || timeZone === undefined || !sheets || !namedRanges)
    return null
  return {
    locale,
    namedRanges,
    namedRangesTruncated: value["named_ranges_truncated"],
    sheets,
    sheetsTruncated: value["sheets_truncated"],
    timeZone,
    title,
    webUrl: safeHttpUrl(value["web_url"]),
  }
}

// Cells arrive as plain values or untrusted nodes; the table shows their text.
function cellRow(value: unknown, columns: string[]): DataRow | null {
  if (!isRecord(value) || !isNonNegativeInteger(value["row"])) return null
  const row: DataRow = { row: value["row"] }
  for (const column of columns) {
    const cell = value[column]
    if (cell === undefined) continue
    const text =
      typeof cell === "number" || typeof cell === "boolean" ? String(cell) : nodeText(cell)
    if (text === null) return null
    row[column] = text
  }
  return row
}

export function parseSheetsRange(value: unknown): SheetsRange | null {
  if (
    !isRecord(value) ||
    !Array.isArray(value["columns"]) ||
    !Array.isArray(value["rows"]) ||
    !isNonNegativeInteger(value["row_count"]) ||
    typeof value["truncated"] !== "boolean"
  )
    return null
  const columns = value["columns"]
  if (
    !columns.every((column): column is string => typeof column === "string" && COLUMN.test(column))
  )
    return null
  const rows = value["rows"].map((row) => cellRow(row, columns))
  const range = nullableText(value["range"])
  const nextRange = nullableText(value["next_range"])
  // A retained preview carries fewer rows than the read returned.
  if (
    rows.some((row) => row === null) ||
    rows.length > value["row_count"] ||
    range === undefined ||
    nextRange === undefined
  )
    return null
  return {
    columns,
    nextRange,
    range,
    rowCount: value["row_count"],
    rows: rows.filter((row) => row !== null),
    truncated: value["truncated"],
    webUrl: safeHttpUrl(value["web_url"]),
  }
}
