// apps/web/src/integrations/mail-attachments.ts

import { nodeText } from "@/components/tool-ui/untrusted-node"
import { isNonNegativeInteger, isRecord } from "@/lib/guards"

export type MailAttachment = {
  contentType: string
  inline: boolean
  name: string
  sizeBytes: number | null
}

export function parseMailAttachment(value: unknown): MailAttachment | null {
  if (!isRecord(value) || typeof value["content_type"] !== "string") return null
  const name = nodeText(value["name"])
  const size = value["size_bytes"]
  if (name === null || (size !== null && !isNonNegativeInteger(size))) return null
  return {
    contentType: value["content_type"],
    inline: value["is_inline"] === true,
    name,
    sizeBytes: size,
  }
}
