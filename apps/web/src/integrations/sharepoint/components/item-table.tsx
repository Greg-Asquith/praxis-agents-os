// apps/web/src/integrations/sharepoint/components/item-table.tsx

import { FileTable } from "@/components/tool-ui/file-table"
import type { DataColumn, DataRow } from "@/components/ui/data-table"

const COLUMNS: DataColumn[] = [
  { key: "name", label: "Name", kind: "text", width: 240 },
  { key: "kind", label: "Kind", kind: "badge", width: 100 },
  { key: "size_bytes", label: "Size (bytes)", kind: "number" },
  { key: "modified_at", label: "Modified", kind: "datetime" },
  { key: "web_url", label: "Open in SharePoint", kind: "link" },
  { key: "path", label: "Path", kind: "text" },
  { key: "content_type", label: "Content type", kind: "text" },
]

export function SharePointItemTable({
  rows,
  hasMore,
  emptyLabel,
}: {
  rows: DataRow[]
  hasMore: boolean
  emptyLabel?: string
}) {
  return (
    <FileTable
      columns={COLUMNS}
      {...(emptyLabel ? { emptyLabel } : {})}
      exportFilename="sharepoint-items.csv"
      hasMore={hasMore}
      moreLabel="More items are available in this folder."
      rows={rows}
    />
  )
}
