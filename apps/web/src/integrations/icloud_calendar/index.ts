// apps/web/src/integrations/icloud_calendar/index.ts

import type { IntegrationUiModule } from "@/integrations/contract"
import { ICloudCalendarConnectHelp } from "@/integrations/icloud_calendar/components/connect-help"
import { ICloudCalendarLogo } from "@/integrations/icloud_calendar/components/logo"
import {
  icloudCalendarListEventsPresenter,
  icloudCalendarReadEventPresenter,
} from "@/integrations/icloud_calendar/presenters/events"
import {
  icloudCalendarCancelEventPresenter,
  icloudCalendarCreateEventPresenter,
  icloudCalendarUpdateEventPresenter,
} from "@/integrations/icloud_calendar/presenters/writes"

export default {
  catalogDescription: "Let agents read and manage the iCloud calendars you choose.",
  ConnectHelp: ICloudCalendarConnectHelp,
  credentialLabel: "App-specific password",
  Logo: ICloudCalendarLogo,
  providerKey: "icloud_calendar",
  toolRowPresenters: [
    icloudCalendarListEventsPresenter,
    icloudCalendarReadEventPresenter,
    icloudCalendarCreateEventPresenter,
    icloudCalendarUpdateEventPresenter,
    icloudCalendarCancelEventPresenter,
  ],
} satisfies IntegrationUiModule
