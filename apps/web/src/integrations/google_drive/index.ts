// apps/web/src/integrations/google_drive/index.ts

import type { IntegrationUiModule } from "@/integrations/contract"
import { GoogleDriveConnectHelp } from "@/integrations/google_drive/components/connect-help"
import { GoogleDriveLogo } from "@/integrations/google_drive/components/logo"
import { googleDriveGetFilePresenter } from "@/integrations/google_drive/presenters/get-file"
import { googleDriveListFolderPresenter } from "@/integrations/google_drive/presenters/list-folder"
import { googleDriveListRecentFilesPresenter } from "@/integrations/google_drive/presenters/list-recent-files"
import { googleDriveReadFilePresenter } from "@/integrations/google_drive/presenters/read-file"
import { googleDriveSaveToFilesPresenter } from "@/integrations/google_drive/presenters/save-to-files"
import { googleDriveSearchFilesPresenter } from "@/integrations/google_drive/presenters/search-files"
import { googleDriveWritesPresenter } from "@/integrations/google_drive/presenters/writes"

export default {
  catalogDescription: "Let agents find, read, create, and copy files in Google Drive.",
  ConnectHelp: GoogleDriveConnectHelp,
  Logo: GoogleDriveLogo,
  providerKey: "google_drive",
  toolRowPresenters: [
    googleDriveSearchFilesPresenter,
    googleDriveListFolderPresenter,
    googleDriveListRecentFilesPresenter,
    googleDriveGetFilePresenter,
    googleDriveReadFilePresenter,
    googleDriveSaveToFilesPresenter,
    googleDriveWritesPresenter,
  ],
} satisfies IntegrationUiModule
