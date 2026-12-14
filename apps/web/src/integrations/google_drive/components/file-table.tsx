// apps/web/src/integrations/google_drive/components/file-table.tsx

import { FileTable } from "@/components/tool-ui/file-table"
import type { DataColumn, DataRow } from "@/components/ui/data-table"

const COLUMNS: DataColumn[] = [
  { key: "name", label: "Name", kind: "text", width: 280 },
  { key: "owner", label: "Owner", kind: "text", width: 140 },
  { key: "modified_at", label: "Modified", kind: "datetime" },
  { key: "web_url", label: "Link", kind: "link", width: 56 },
  { key: "file_type", label: "Type", kind: "text", hidden: true },
]

export function GoogleDriveFileTable({
  emptyLabel,
  hasMore = false,
  moreLabel = "",
  rows,
}: {
  emptyLabel: string
  hasMore?: boolean
  moreLabel?: string
  rows: DataRow[]
}) {
  return (
    <FileTable
      columns={COLUMNS}
      emptyLabel={emptyLabel}
      exportFilename="google-drive-files.csv"
      hasMore={hasMore}
      kindKey="kind"
      linkLabel="Open in Google Drive"
      moreLabel={moreLabel}
      rows={rows}
    />
  )
}
