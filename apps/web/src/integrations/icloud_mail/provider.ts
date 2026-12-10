// apps/web/src/integrations/icloud_mail/provider.ts

import { ICloudMailLogo } from "@/integrations/icloud_mail/components/logo"
import type { IntegrationProviderUi } from "@/integrations/provider-ui"

export const icloudMailProvider: IntegrationProviderUi = {
  contextLabel: "Mailbox",
  externalLabel: "Email",
  fallbackDisplayName: "Selected Mailbox",
  Logo: ICloudMailLogo,
  name: "iCloud Mail",
  providerKey: "icloud_mail",
}
