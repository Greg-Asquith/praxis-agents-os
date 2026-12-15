// apps/web/src/integrations/google_drive/components/range-table.tsx

import { appConfig } from "@/integrations/contract"
import { EmptyResult } from "@/components/tool-ui/empty-result"
import { FileHeading } from "@/components/tool-ui/file-heading"
import { DataTable } from "@/components/ui/data-table"
import type { SheetsRange } from "@/integrations/google_drive/lib/sheets"

function rangeNote(range: SheetsRange): string | null {
  if (!range.truncated) return null
  return range.nextRange
    ? `${appConfig.shortName} read part of the range. The rest starts at ${range.nextRange}.`
    : `${appConfig.shortName} read part of the range.`
}

export function GoogleSheetsRangeTable({ range }: { range: SheetsRange }) {
  const columns = [
    { key: "row", label: "Row", kind: "number" as const, width: 64 },
    ...range.columns.map((column) => ({ key: column, label: column, kind: "text" as const })),
  ]
  return (
    <div className="grid min-w-0 gap-3">
      <FileHeading
        linkLabel="Open in Google Sheets"
        name={range.range ?? "Range"}
        webUrl={range.webUrl}
      />
      {range.rows.length > 0 ? (
        <DataTable
          columns={columns}
          exportFilename="google-sheets-range.csv"
          pageSize={25}
          rows={range.rows}
          truncationNote={rangeNote(range)}
        />
      ) : (
        <EmptyResult>These cells are empty.</EmptyResult>
      )}
    </div>
  )
}
