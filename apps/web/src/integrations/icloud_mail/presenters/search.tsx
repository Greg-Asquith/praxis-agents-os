// apps/web/src/integrations/icloud_mail/presenters/search.tsx

import { MessageList } from "@/components/tool-ui/message"
import { ICloudMessageRow } from "@/integrations/icloud_mail/components/message"
import { searchMessages } from "@/integrations/icloud_mail/lib/messages"
import { icloudSearchDetails } from "@/integrations/icloud_mail/lib/tool-details"
import { icloudMailProvider } from "@/integrations/icloud_mail/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"

export const icloudMailSearchPresenter = defineIntegrationReadPresenter(icloudMailProvider, {
  ariaLabel: "iCloud Mail search results",
  details: icloudSearchDetails,
  emptyLabel: "No mailboxes were searched.",
  heading: "Search iCloud Mail",
  parseResult: searchMessages,
  progressLabel: "Searching mailboxes…",
  render: (messages, entry) => (
    <MessageList
      ariaLabel={`Messages in ${entry.displayName}`}
      emptyLabel="No matching messages found."
      items={messages}
      keyOf={(message) => message.messageKey}
      renderItem={(message) => <ICloudMessageRow message={message} />}
    />
  ),
  tool: "icloud_mail_search_messages",
})
