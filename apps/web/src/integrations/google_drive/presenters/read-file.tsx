// apps/web/src/integrations/google_drive/presenters/read-file.tsx

import { GoogleDriveFileText } from "@/integrations/google_drive/components/file-text"
import { parseDriveFileText } from "@/integrations/google_drive/lib/files"
import { googleDriveProvider } from "@/integrations/google_drive/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"

export const googleDriveReadFilePresenter = defineIntegrationReadPresenter(googleDriveProvider, {
  ariaLabel: "Read Google Drive file results",
  emptyLabel: "No Google Drive account returned this file.",
  heading: "Read Google Drive File",
  parseResult: parseDriveFileText,
  progressLabel: "Reading file…",
  render: (file) => <GoogleDriveFileText file={file} />,
  tool: "google_drive_read_file",
})
