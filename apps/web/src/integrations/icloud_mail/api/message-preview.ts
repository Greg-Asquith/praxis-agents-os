// apps/web/src/integrations/icloud_mail/api/message-preview.ts

import { providerPreviewQueryOptions } from "@/components/tool-ui/provider-preview-queries"

export function icloudMessagePreviewQueryOptions(
  conversationId: string | null,
  mailboxId: string,
  messageKey: string
) {
  return providerPreviewQueryOptions({
    conversationId,
    providerKey: "icloud_mail",
    kind: "icloud_mail_message",
    scopeId: mailboxId,
    ref: messageKey,
  })
}
