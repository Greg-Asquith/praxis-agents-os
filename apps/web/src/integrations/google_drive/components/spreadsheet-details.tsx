// apps/web/src/integrations/google_drive/components/spreadsheet-details.tsx

import { FileHeading } from "@/components/tool-ui/file-heading"
import { Badge } from "@/components/ui/badge"
import { DataTable } from "@/components/ui/data-table"
import type { SheetsSheet, SheetsSpreadsheet } from "@/integrations/google_drive/lib/sheets"

const SHEET_COLUMNS = [
  { key: "title", label: "Sheet", kind: "text" as const, width: 220 },
  { key: "size", label: "Size", kind: "text" as const, width: 200 },
  { key: "notes", label: "Notes", kind: "text" as const, width: 200 },
]
const RANGE_COLUMNS = [
  { key: "name", label: "Named Range", kind: "text" as const, width: 200 },
  { key: "range", label: "Cells", kind: "text" as const, width: 240 },
]
const KIND_LABELS: Record<string, string> = { chart: "Chart sheet", data_source: "Connected data" }

function sheetSize(sheet: SheetsSheet): string {
  if (sheet.rowCount === null || sheet.columnCount === null) return "—"
  return `${sheet.rowCount.toLocaleString()} rows × ${sheet.columnCount.toLocaleString()} columns`
}

function sheetNotes(sheet: SheetsSheet): string {
  return [
    KIND_LABELS[sheet.kind] ?? null,
    sheet.hidden ? "Hidden" : null,
    sheet.frozenRows === 1
      ? "1 header row"
      : sheet.frozenRows > 1
        ? `${String(sheet.frozenRows)} header rows`
        : null,
  ]
    .filter(Boolean)
    .join(" · ")
}

export function GoogleSheetsSpreadsheetDetails({
  spreadsheet,
}: {
  spreadsheet: SheetsSpreadsheet
}) {
  const facts = [spreadsheet.locale, spreadsheet.timeZone].filter(Boolean).join(" · ")
  return (
    <div className="grid min-w-0 gap-3">
      <FileHeading
        linkLabel="Open in Google Sheets"
        name={spreadsheet.title}
        webUrl={spreadsheet.webUrl}
      >
        {facts ? <p className="text-muted-foreground mt-0.5 text-xs">{facts}</p> : null}
      </FileHeading>
      <DataTable
        columns={SHEET_COLUMNS}
        exportFilename="google-sheets-sheets.csv"
        pageSize={25}
        renderCell={(column, row) =>
          column.key === "notes" && row["linked"] === true ? (
            <span className="flex flex-wrap items-center gap-2">
              <Badge variant="secondary">From the link</Badge>
              {typeof row["notes"] === "string" && row["notes"] ? row["notes"] : null}
            </span>
          ) : null
        }
        rowNoun={["sheet", "sheets"]}
        rows={spreadsheet.sheets.map((sheet) => ({
          linked: sheet.linked,
          notes: sheetNotes(sheet),
          size: sheetSize(sheet),
          title: sheet.title,
        }))}
        truncationNote={spreadsheet.sheetsTruncated ? "This spreadsheet has more sheets." : null}
      />
      {spreadsheet.namedRanges.length > 0 ? (
        <DataTable
          columns={RANGE_COLUMNS}
          exportFilename="google-sheets-named-ranges.csv"
          pageSize={25}
          renderCell={(column, row) =>
            column.key === "range" && typeof row["range"] === "string" ? (
              <span className="font-mono text-xs">{row["range"]}</span>
            ) : null
          }
          rowNoun={["named range", "named ranges"]}
          rows={spreadsheet.namedRanges.map((range) => ({ ...range }))}
          truncationNote={
            spreadsheet.namedRangesTruncated ? "This spreadsheet has more named ranges." : null
          }
        />
      ) : null}
    </div>
  )
}
