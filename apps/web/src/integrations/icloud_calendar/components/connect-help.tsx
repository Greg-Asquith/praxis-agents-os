// apps/web/src/integrations/icloud_calendar/components/connect-help.tsx

import { appConfig } from "@/integrations/contract"
import { AppleConnectHelp } from "@/integrations/apple-connect-help"

export function ICloudCalendarConnectHelp() {
  return (
    <AppleConnectHelp
      accountBody="Enter the email you sign in to your Apple Account with. After connecting, choose which calendars agents can see. Only you can use this connection, and agents can read events but never change them."
      accountTitle="Use your Apple Account email"
      passwordName={`${appConfig.shortName} Calendar`}
    />
  )
}
