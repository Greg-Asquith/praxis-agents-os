// apps/web/src/integrations/icloud_mail/components/connect-help.tsx

import { appConfig } from "@/integrations/contract"
import { AppleConnectHelp } from "@/integrations/apple-connect-help"

export function ICloudMailConnectHelp() {
  return (
    <AppleConnectHelp
      accountBody="Enter your iCloud Mail address, such as name@icloud.com. If your Apple Account uses another email, use your iCloud Mail address instead. Only you can use this connection, and agents can read your mail but never mark it as read."
      accountTitle="Use your iCloud Mail address"
      passwordName={`${appConfig.shortName} Mail`}
    />
  )
}
