// apps/web/src/integrations/google_drive/presenters/get-file.tsx

import { GoogleDriveFileDetails } from "@/integrations/google_drive/components/file-details"
import { parseDriveFileDetails } from "@/integrations/google_drive/lib/files"
import { googleDriveProvider } from "@/integrations/google_drive/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"

export const googleDriveGetFilePresenter = defineIntegrationReadPresenter(googleDriveProvider, {
  ariaLabel: "Google Drive file details",
  emptyLabel: "No Google Drive account returned this file.",
  heading: "Google Drive File Details",
  parseResult: parseDriveFileDetails,
  progressLabel: "Getting file details…",
  render: (file) => <GoogleDriveFileDetails file={file} />,
  tool: "google_drive_get_file",
})
