// apps/web/src/integrations/icloud_calendar/provider.ts

import { ICloudCalendarLogo } from "@/integrations/icloud_calendar/components/logo"
import type { IntegrationProviderUi } from "@/integrations/provider-ui"

// Calendar identifiers are collection paths, so cards show only the calendar name.
export const icloudCalendarProvider: IntegrationProviderUi = {
  contextLabel: "Calendar",
  externalLabel: null,
  fallbackDisplayName: "Selected Calendar",
  Logo: ICloudCalendarLogo,
  name: "iCloud Calendar",
  providerKey: "icloud_calendar",
}
