// apps/web/src/integrations/google_drive/presenters/list-folder.tsx

import { GoogleDriveFileTable } from "@/integrations/google_drive/components/file-table"
import { parseDriveFiles } from "@/integrations/google_drive/lib/files"
import { googleDriveProvider } from "@/integrations/google_drive/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"

export const googleDriveListFolderPresenter = defineIntegrationReadPresenter(googleDriveProvider, {
  ariaLabel: "Google Drive folder",
  emptyLabel: "This folder is empty.",
  heading: "Google Drive Folder",
  parseResult: parseDriveFiles,
  progressLabel: "Listing folder…",
  render: ({ rows, hasMore }) => (
    <GoogleDriveFileTable
      emptyLabel="This folder is empty."
      hasMore={hasMore}
      moreLabel="More items are in this folder."
      rows={rows}
    />
  ),
  tool: "google_drive_list_folder",
})
