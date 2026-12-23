// apps/web/src/features/conversations/components/tools/datasets/dataset-tool-row.tsx

import { DatabaseIcon, TriangleAlertIcon } from "lucide-react"
import type { ReactNode } from "react"

import { FanOutSkeleton } from "@/components/tool-ui/fan-out-shell"
import { ToolResultCard } from "@/components/tool-ui/result-card"
import { ResultPreviewNotice } from "@/components/tool-ui/result-preview-notice"
import { ToolHeading } from "@/components/tool-ui/tool-heading"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { DataTable, type DataColumn, type DataRow } from "@/components/ui/data-table"
import { FailedToolCard } from "@/features/conversations/components/tool-rows/failed-tool-card"
import { ActivityStatusBadge } from "@/features/conversations/components/tool-rows/tool-activity-status"
import {
  datasetToolResult,
  isDatasetToolName,
  type DatasetListResult,
  type DatasetQueryResult,
  type DatasetToolName,
  type StoredDatasetResult,
} from "@/features/conversations/components/tools/datasets/dataset-tool-result"
import type { ToolActivity } from "@/features/conversations/message-parts"
import { friendlyResultText } from "@/features/conversations/tool-ui"
import { formatBytes, pluralize, titleCaseToken } from "@/lib/format"
import { normalizeRecord, stringValue } from "@/lib/guards"
import { providerKeyForToolName } from "@/integrations/registry"

const PAGE_SIZE = 10

const RUNNING_LABELS: Record<DatasetToolName, string> = {
  list_datasets: "Checking Saved Tables",
  load_dataset: "Loading a File as a Table",
  query_datasets: "Querying Saved Tables",
  save_dataset: "Saving a Table",
}

const FAILED_LABELS: Record<DatasetToolName, string> = {
  list_datasets: "Check Saved Tables",
  load_dataset: "Load a File as a Table",
  query_datasets: "Query Saved Tables",
  save_dataset: "Save a Table",
}

const SOURCE_LABELS: Record<string, string> = {
  load_dataset: "File",
  save_dataset: "Saved by the agent",
}

const LIST_COLUMNS: DataColumn[] = [
  { key: "name", kind: "text", label: "Table", width: "auto" },
  { key: "source", kind: "text", label: "Source" },
  { key: "rows", kind: "number", label: "Rows" },
  { key: "columns", kind: "number", label: "Columns" },
  { key: "size", kind: "text", label: "Size", width: 96 },
]

const STATUS_COLUMN: DataColumn = { key: "status", kind: "status", label: "Status" }

export function DatasetToolRow({
  activity,
  defaultOpen,
}: {
  activity: ToolActivity
  defaultOpen: boolean
}) {
  if (!isDatasetToolName(activity.name)) return null
  // A script's calls keep no arguments once the conversation reloads.
  const args = normalizeRecord(activity.args) ?? {}
  const sql = stringValue(args["sql"])

  if (activity.status === "running") {
    const label = RUNNING_LABELS[activity.name]
    const name = stringValue(args["alias"])
    return (
      <FanOutSkeleton
        running
        heading={<ToolHeading icon={DatabaseIcon}>{label}</ToolHeading>}
        label={`${label}…`}
        {...(name ? { summary: `Table: ${name}` } : {})}
      />
    )
  }
  if (activity.status === "failed") {
    return (
      <FailedToolCard
        activity={activity}
        argFields={[]}
        defaultOpen={defaultOpen}
        iconToken="database"
        label={FAILED_LABELS[activity.name]}
        message={failureMessage(activity)}
      >
        <SqlDisclosure sql={sql} />
      </FailedToolCard>
    )
  }
  const result = datasetToolResult(activity.name, activity.result)
  if (!result) return null
  if (result.kind === "list") return <ListCard defaultOpen={defaultOpen} result={result} />
  if (result.kind === "stored") return <StoredCard defaultOpen={defaultOpen} result={result} />
  return <QueryCard defaultOpen={defaultOpen} result={result} sql={sql} />
}

function ListCard({ defaultOpen, result }: { defaultOpen: boolean; result: DatasetListResult }) {
  const count = result.datasets.length
  const incomplete = result.datasets.filter((dataset) => dataset.incomplete).length
  return (
    <ToolResultCard
      ariaLabel="Saved tables in this conversation"
      defaultOpen={defaultOpen}
      expandable={count > 0}
      heading={<ToolHeading icon={DatabaseIcon}>Checked Saved Tables</ToolHeading>}
      summary={
        count > 0
          ? result.datasets.map((dataset) => dataset.name).join(", ")
          : "This conversation has no saved tables."
      }
      trailing={
        incomplete > 0 ? (
          <Badge variant="warning">Incomplete</Badge>
        ) : (
          <ActivityStatusBadge status="completed" />
        )
      }
    >
      <div className="grid min-w-0 gap-3">
        {incomplete > 0 ? (
          <Notice title={`${counted(incomplete, "Table")} Incomplete`}>
            A report stopped at its row limit or an account failed, so totals from{" "}
            {incomplete === 1 ? "this table" : "these tables"} are partial.
          </Notice>
        ) : null}
        <DataTable
          columns={incomplete > 0 ? [...LIST_COLUMNS, STATUS_COLUMN] : LIST_COLUMNS}
          exportFilename="saved-tables.csv"
          pageSize={PAGE_SIZE}
          rowDetails={false}
          rowNoun={["table", "tables"]}
          rows={result.datasets.map((dataset) => ({
            columns: dataset.columnCount,
            name: dataset.name,
            rows: dataset.rowCount,
            size: formatBytes(dataset.sizeBytes),
            source: sourceLabel(dataset.toolName),
            status: dataset.incomplete ? "Incomplete" : "Complete",
          }))}
        />
      </div>
    </ToolResultCard>
  )
}

// A report saved for a script names its service, such as Google Ads.
function sourceLabel(toolName: string): string {
  return (
    SOURCE_LABELS[toolName] ??
    titleCaseToken(providerKeyForToolName(toolName) ?? toolName, "Another tool")
  )
}

function StoredCard({
  defaultOpen,
  result,
}: {
  defaultOpen: boolean
  result: StoredDatasetResult
}) {
  const heading = result.fileName ? `Loaded ${result.fileName}` : `Saved ${result.name}`
  const failed = result.failedAccounts.length
  const incomplete = failed > 0 || result.uncalculatedCount > 0
  return (
    <ToolResultCard
      ariaLabel={heading}
      defaultOpen={defaultOpen}
      details={[
        { label: "Table", value: result.name },
        { label: "Rows", value: result.rowCount.toLocaleString("en-GB") },
        { label: "Columns", value: result.columnCount.toLocaleString("en-GB") },
        { label: "Size", value: formatBytes(result.sizeBytes) },
        ...(result.columns.length > 0
          ? [
              {
                label: "Column Types",
                value: result.columns.map(({ name, type }) => `${name}: ${type}`).join("\n"),
              },
            ]
          : []),
      ]}
      heading={<ToolHeading icon={DatabaseIcon}>{heading}</ToolHeading>}
      summary={`${counted(result.rowCount, "row")} and ${counted(result.columnCount, "column")}${result.fileName ? `, saved as ${result.name}` : ""}`}
      trailing={
        incomplete ? (
          <Badge variant="warning">Incomplete</Badge>
        ) : (
          <ActivityStatusBadge status="completed" />
        )
      }
    >
      <div className="grid min-w-0 gap-3">
        {failed > 0 ? (
          <Notice title={`${counted(failed, "Account")} Left Out`}>
            <ul className="grid gap-1">
              {result.failedAccounts.map((account, index) => (
                <li key={`${String(index)}:${account.name}`}>
                  {account.message ? `${account.name}: ${account.message}` : account.name}
                </li>
              ))}
            </ul>
          </Notice>
        ) : null}
        {result.uncalculatedCount > 0 ? (
          <Notice title={`${counted(result.uncalculatedCount, "Formula")} Without a Value`}>
            Those cells are blank in the table. Open the workbook in Excel and save it to calculate
            them, then load it again.
          </Notice>
        ) : null}
        {result.sampleRows.length > 0 ? (
          <RowsTable
            columns={result.columns.map(({ name }) => name)}
            exportFilename={`${result.name}-first-rows.csv`}
            rows={result.sampleRows}
            {...(result.sampleRows.length < result.rowCount
              ? { summary: `First rows of ${result.rowCount.toLocaleString("en-GB")}` }
              : {})}
          />
        ) : (
          <p className="text-muted-foreground text-sm">This table has no rows.</p>
        )}
      </div>
    </ToolResultCard>
  )
}

function QueryCard({
  defaultOpen,
  result,
  sql,
}: {
  defaultOpen: boolean
  result: DatasetQueryResult
  sql: string | null
}) {
  const heading =
    result.datasets.length > 0 ? `Queried ${result.datasets.join(", ")}` : "Queried Saved Tables"
  return (
    <ToolResultCard
      ariaLabel={heading}
      defaultOpen={defaultOpen}
      details={[
        ...(result.datasets.length > 0
          ? [{ label: "Tables", value: result.datasets.join(", ") }]
          : []),
        { label: "Rows Returned", value: result.rowCount.toLocaleString("en-GB") },
        ...(sql ? [{ label: "SQL", value: sql }] : []),
      ]}
      heading={<ToolHeading icon={DatabaseIcon}>{heading}</ToolHeading>}
      summary={`${counted(result.rowCount, "row")} returned${result.truncated ? ", and more matched" : ""}`}
      trailing={
        result.truncated ? (
          <Badge variant="warning">More Rows Matched</Badge>
        ) : (
          <ActivityStatusBadge status="completed" />
        )
      }
    >
      <div className="grid min-w-0 gap-3">
        {result.preview ? (
          <ResultPreviewNotice data={result.preview.data} preview={result.preview} />
        ) : null}
        {result.rows.length > 0 ? (
          <RowsTable
            columns={result.columns}
            exportFilename={`${result.datasets.join("-") || "query"}.csv`}
            rows={result.rows}
          />
        ) : (
          <p className="text-muted-foreground text-sm">No rows matched.</p>
        )}
        <SqlDisclosure sql={sql} />
      </div>
    </ToolResultCard>
  )
}

function RowsTable({
  columns,
  exportFilename,
  rows,
  summary,
}: {
  columns: string[]
  exportFilename: string
  rows: Record<string, unknown>[]
  summary?: string
}) {
  return (
    <DataTable
      columns={columns.map((key) => ({
        key,
        kind: rows.some((row) => typeof row[key] === "number") ? "number" : "text",
        label: key,
      }))}
      exportFilename={exportFilename}
      pageSize={PAGE_SIZE}
      rowDetails={false}
      rows={rows.map(tableRow)}
      summary={summary}
    />
  )
}

// The table shows only single values, so nested ones become JSON text.
function tableRow(row: Record<string, unknown>): DataRow {
  return Object.fromEntries(
    Object.entries(row).map(([key, value]) => [
      key,
      typeof value === "object" && value !== null ? JSON.stringify(value) : value,
    ])
  )
}

function Notice({ children, title }: { children: ReactNode; title: string }) {
  return (
    <Alert>
      <TriangleAlertIcon className="text-warning" />
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription className="wrap-anywhere">{children}</AlertDescription>
    </Alert>
  )
}

function SqlDisclosure({ sql }: { sql: string | null }) {
  if (!sql) return null
  return (
    <details className="min-w-0">
      <summary className="text-muted-foreground hover:text-foreground w-fit cursor-pointer text-xs font-medium">
        Show SQL
      </summary>
      <pre className="bg-muted/50 mt-2 max-h-72 overflow-auto rounded-md p-3 font-mono text-xs wrap-break-word whitespace-pre-wrap">
        <code>{sql}</code>
      </pre>
    </details>
  )
}

function failureMessage(activity: ToolActivity): string | null {
  const message = friendlyResultText(activity.result) ?? friendlyResultText(activity.resultExcerpt)
  // Script errors lead with the tool name.
  const prefix = `${activity.name}: `
  return message?.startsWith(prefix) ? message.slice(prefix.length) : message
}

function counted(count: number, noun: string): string {
  return `${count.toLocaleString("en-GB")} ${pluralize(count, noun)}`
}
