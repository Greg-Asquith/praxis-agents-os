// apps/web/src/integrations/icloud_mail/index.ts

import type { IntegrationUiModule } from "@/integrations/contract"
import { ICloudMailConnectHelp } from "@/integrations/icloud_mail/components/connect-help"
import { ICloudMailLogo } from "@/integrations/icloud_mail/components/logo"
import { icloudMailFoldersPresenter } from "@/integrations/icloud_mail/presenters/folders"
import { icloudMailReadPresenter } from "@/integrations/icloud_mail/presenters/read"
import { icloudMailSearchPresenter } from "@/integrations/icloud_mail/presenters/search"
import { icloudMailWritePresenter } from "@/integrations/icloud_mail/presenters/writes"

export default {
  catalogDescription:
    "Let agents find and read your iCloud email without marking it as read, and send email or save drafts you approve.",
  ConnectHelp: ICloudMailConnectHelp,
  credentialLabel: "App-specific password",
  Logo: ICloudMailLogo,
  providerKey: "icloud_mail",
  toolRowPresenters: [
    icloudMailSearchPresenter,
    icloudMailReadPresenter,
    icloudMailFoldersPresenter,
    icloudMailWritePresenter,
  ],
} satisfies IntegrationUiModule
