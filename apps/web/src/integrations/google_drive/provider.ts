// apps/web/src/integrations/google_drive/provider.ts

import { GoogleDriveLogo } from "@/integrations/google_drive/components/logo"
import type { IntegrationProviderUi } from "@/integrations/provider-ui"

export const googleDriveProvider: IntegrationProviderUi = {
  contextLabel: "Account",
  externalLabel: null,
  fallbackDisplayName: "Selected account",
  Logo: GoogleDriveLogo,
  name: "Google Drive",
  providerKey: "google_drive",
}
