// apps/web/src/integrations/mail-writes.ts

import type { FanOutDetail } from "@/components/tool-ui/fan-out-shell"
import { compactDetails } from "@/integrations/tool-details"
import { isRecord, isStringArray, stringList } from "@/lib/guards"

export type MailSendArgs = {
  bcc: string[]
  body: string
  cc: string[]
  subject: string
  to: string[]
}

type MailRecipients = { bcc?: string[]; cc: string[]; to: string[] }

export function parseMailSendArgs(value: unknown): MailSendArgs | null {
  if (
    !isRecord(value) ||
    !isStringArray(value["to"]) ||
    typeof value["subject"] !== "string" ||
    typeof value["body_html"] !== "string"
  ) {
    return null
  }
  return {
    bcc: stringList(value["bcc"]),
    body: value["body_html"],
    cc: stringList(value["cc"]),
    subject: value["subject"],
    to: value["to"],
  }
}

export function mailRecipientRows(args: MailRecipients): FanOutDetail[] {
  return compactDetails([
    args.to.length > 0 ? { label: "To", value: args.to.join(", ") } : null,
    args.cc.length > 0 ? { label: "Cc", value: args.cc.join(", ") } : null,
    args.bcc?.length ? { label: "Bcc", value: args.bcc.join(", ") } : null,
  ])
}

// The subject follows To so the card summary reads like an email header.
export function mailWriteDetails(
  args: (MailRecipients & { subject: string | null }) | null
): FanOutDetail[] {
  if (!args) return []
  const [to, ...rest] = mailRecipientRows(args)
  return compactDetails([
    to ?? null,
    args.subject ? { label: "Subject", value: args.subject } : null,
    ...rest,
  ])
}
