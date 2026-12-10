// apps/web/src/integrations/gmail/lib/write-args.ts

import { isRecord } from "@/lib/guards"

export function parseGmailSentMessageId(value: unknown): string | null {
  return isRecord(value) && typeof value["message_id"] === "string" ? value["message_id"] : null
}
