// apps/web/src/integrations/google_drive/presenters/search-files.tsx

import { GoogleDriveFileTable } from "@/integrations/google_drive/components/file-table"
import { parseDriveFiles } from "@/integrations/google_drive/lib/files"
import { googleDriveProvider } from "@/integrations/google_drive/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"
import { compactDetails, stringDetail } from "@/integrations/tool-details"

const FILE_TYPE_LABELS: Record<string, string> = {
  document: "Documents",
  folder: "Folders",
  pdf: "PDFs",
  presentation: "Presentations",
  spreadsheet: "Spreadsheets",
}

export const googleDriveSearchFilesPresenter = defineIntegrationReadPresenter(googleDriveProvider, {
  ariaLabel: "Google Drive search results",
  details: (args) => {
    const fileType = stringDetail(args, "file_type", "File Type")
    return compactDetails([
      stringDetail(args, "query", "Search"),
      fileType && FILE_TYPE_LABELS[fileType.value]
        ? { ...fileType, value: FILE_TYPE_LABELS[fileType.value] ?? fileType.value }
        : null,
    ])
  },
  emptyLabel: "No Google Drive accounts were searched.",
  heading: "Search Google Drive",
  parseResult: parseDriveFiles,
  progressLabel: "Searching Google Drive…",
  render: ({ rows, hasMore }) => (
    <GoogleDriveFileTable
      emptyLabel="No matching files found."
      hasMore={hasMore}
      moreLabel="More files match. Narrow the search to see them."
      rows={rows}
    />
  ),
  tool: "google_drive_search_files",
})
