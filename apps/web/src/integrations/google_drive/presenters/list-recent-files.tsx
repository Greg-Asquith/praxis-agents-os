// apps/web/src/integrations/google_drive/presenters/list-recent-files.tsx

import { GoogleDriveFileTable } from "@/integrations/google_drive/components/file-table"
import { parseDriveFiles } from "@/integrations/google_drive/lib/files"
import { googleDriveProvider } from "@/integrations/google_drive/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"

export const googleDriveListRecentFilesPresenter = defineIntegrationReadPresenter(
  googleDriveProvider,
  {
    ariaLabel: "Recent Google Drive files",
    emptyLabel: "No Google Drive accounts returned files.",
    heading: "Recent Google Drive Files",
    parseResult: parseDriveFiles,
    progressLabel: "Listing recent files…",
    render: ({ rows, hasMore }) => (
      <GoogleDriveFileTable
        emptyLabel="No recent files found."
        hasMore={hasMore}
        moreLabel="More recent files are available."
        rows={rows}
      />
    ),
    tool: "google_drive_list_recent_files",
  }
)
