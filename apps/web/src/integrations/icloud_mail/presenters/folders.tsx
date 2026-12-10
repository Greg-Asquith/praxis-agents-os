// apps/web/src/integrations/icloud_mail/presenters/folders.tsx

import { EmptyResult } from "@/components/tool-ui/empty-result"
import { DataTable, type DataColumn } from "@/components/ui/data-table"
import { folderRows } from "@/integrations/icloud_mail/lib/messages"
import { icloudMailProvider } from "@/integrations/icloud_mail/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"

const COLUMNS: DataColumn[] = [
  { key: "name", label: "Folder", kind: "text", width: "auto" },
  { key: "special_use", label: "Use", kind: "text" },
  { key: "unread_count", label: "Unread", kind: "number", align: "right" },
  { key: "total_count", label: "Messages", kind: "number", align: "right" },
]

export const icloudMailFoldersPresenter = defineIntegrationReadPresenter(icloudMailProvider, {
  ariaLabel: "iCloud Mail folders",
  emptyLabel: "No mailboxes returned a result.",
  heading: "List iCloud Mail Folders",
  parseResult: folderRows,
  progressLabel: "Listing folders…",
  render: (rows) =>
    rows.length === 0 ? (
      <EmptyResult>No folders found.</EmptyResult>
    ) : (
      <DataTable
        columns={COLUMNS}
        exportFilename="icloud-mail-folders.csv"
        pageSize={25}
        rowNoun={["Folder", "Folders"]}
        rows={rows}
      />
    ),
  tool: "icloud_mail_list_folders",
})
