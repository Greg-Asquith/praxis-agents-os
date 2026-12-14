// apps/web/src/integrations/google_drive/presenters/save-to-files.tsx

import { FileHeading } from "@/components/tool-ui/file-heading"
import { parseDriveSavedFile } from "@/integrations/google_drive/lib/files"
import { googleDriveProvider } from "@/integrations/google_drive/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"
import { SavedFileSummary } from "@/integrations/saved-file-summary"

export const googleDriveSaveToFilesPresenter = defineIntegrationReadPresenter(googleDriveProvider, {
  ariaLabel: "Save Google Drive file to Files results",
  emptyLabel: "No Google Drive account returned this file.",
  heading: "Save Google Drive File to Files",
  parseResult: parseDriveSavedFile,
  progressLabel: "Saving file to Files…",
  render: (file) => (
    <div className="grid min-w-0 gap-3">
      <div>
        <p className="text-muted-foreground mb-1 text-xs">From Google Drive</p>
        <FileHeading
          linkLabel="Open in Google Drive"
          name={file.source.name}
          webUrl={file.source.webUrl}
        >
          <p className="text-muted-foreground mt-0.5 text-xs">{file.source.fileType}</p>
        </FileHeading>
      </div>
      <SavedFileSummary file={file} />
    </div>
  ),
  tool: "google_drive_save_to_files",
})
