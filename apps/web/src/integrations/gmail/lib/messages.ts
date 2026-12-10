// apps/web/src/integrations/gmail/lib/messages.ts

import { contactLabel, nodeText } from "@/components/tool-ui/untrusted-node"
import { parseMailAttachment, type MailAttachment } from "@/integrations/mail-attachments"
import { isRecord, parseList } from "@/lib/guards"

export type GmailMessage = {
  mailboxId: string
  messageId: string
  receivedAt: string | null
  sender: string
  subject: string
  to: string
  unread: boolean
}

export type GmailMessageSummary = GmailMessage & { snippet: string }

export type GmailMessageDetail = GmailMessage & {
  attachments: MailAttachment[]
  body: string
  cc: string
  truncated: boolean
}

function contacts(value: unknown): string | null {
  return parseList(value, contactLabel)?.join(", ") ?? null
}

function message(value: unknown): GmailMessage | null {
  if (!isRecord(value) || !isRecord(value["reference"])) return null
  const ref = value["reference"]
  const subject = nodeText(value["subject"])
  const sender = contactLabel(value["sender"])
  const to = contacts(value["to"])
  const receivedAt = value["received_at"]
  if (
    ref["entity_kind"] !== "gmail_message" ||
    typeof ref["mailbox_id"] !== "string" ||
    typeof ref["message_id"] !== "string" ||
    subject === null ||
    sender === null ||
    to === null ||
    typeof value["unread"] !== "boolean" ||
    (receivedAt !== null && typeof receivedAt !== "string")
  )
    return null
  return {
    mailboxId: ref["mailbox_id"],
    messageId: ref["message_id"],
    receivedAt: receivedAt ?? null,
    sender,
    subject,
    to,
    unread: value["unread"],
  }
}

function summary(value: unknown): GmailMessageSummary | null {
  const parsed = message(value)
  const snippet = isRecord(value) ? nodeText(value["snippet"]) : null
  return parsed && snippet !== null ? { ...parsed, snippet } : null
}

export function parseGmailSearchResult(value: unknown): GmailMessageSummary[] | null {
  return isRecord(value) ? parseList(value["messages"], summary) : null
}

export function parseGmailMessage(value: unknown): GmailMessageDetail | null {
  const parsed = message(value)
  if (!parsed || !isRecord(value) || typeof value["truncated"] !== "boolean") return null
  const body = nodeText(value["body"])
  const cc = contacts(value["cc"])
  const attachments = parseList(value["attachments"], parseMailAttachment)
  if (body === null || cc === null || attachments === null) return null
  return { ...parsed, attachments, body, cc, truncated: value["truncated"] }
}
