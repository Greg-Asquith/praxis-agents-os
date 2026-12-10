// apps/web/src/integrations/icloud_calendar/index.ts

import type { IntegrationUiModule } from "@/integrations/contract"
import { ICloudCalendarConnectHelp } from "@/integrations/icloud_calendar/components/connect-help"
import { ICloudCalendarLogo } from "@/integrations/icloud_calendar/components/logo"
import {
  icloudCalendarListEventsPresenter,
  icloudCalendarReadEventPresenter,
} from "@/integrations/icloud_calendar/presenters/events"

export default {
  catalogDescription: "Let agents read the iCloud calendars you choose.",
  ConnectHelp: ICloudCalendarConnectHelp,
  credentialLabel: "App-specific password",
  Logo: ICloudCalendarLogo,
  providerKey: "icloud_calendar",
  toolRowPresenters: [icloudCalendarListEventsPresenter, icloudCalendarReadEventPresenter],
} satisfies IntegrationUiModule
