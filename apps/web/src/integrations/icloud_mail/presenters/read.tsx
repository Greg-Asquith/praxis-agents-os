// apps/web/src/integrations/icloud_mail/presenters/read.tsx

import { ICloudMessageBody } from "@/integrations/icloud_mail/components/message"
import { readMessage } from "@/integrations/icloud_mail/lib/messages"
import { icloudMailProvider } from "@/integrations/icloud_mail/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"

export const icloudMailReadPresenter = defineIntegrationReadPresenter(icloudMailProvider, {
  ariaLabel: "iCloud Mail message",
  emptyLabel: "No mailbox returned this message.",
  heading: "Read iCloud Mail Message",
  parseResult: readMessage,
  progressLabel: "Reading message…",
  render: (message) => <ICloudMessageBody message={message} />,
  tool: "icloud_mail_read_message",
})
