// apps/web/src/integrations/icloud_mail/lib/write-args.ts

import type { MessageOutcome } from "@/components/tool-ui/message-outcome"
import { isNullableString, isOneOf, isRecord, stringList } from "@/lib/guards"

/** A reply's recipients and subject come from the original, so only the approval shows them. */
export type ICloudMailReplyArgs = {
  body: string
  cc: string[]
  /** Identifies the original, so the card can tell when it changes. */
  messageKey: string | null
  replyAll: boolean
  subject: string | null
  to: string[]
}

/** A draft may have no recipients yet, and an edit names only the parts it changes. */
export type ICloudMailDraftArgs = {
  bcc: string[]
  body: string | null
  cc: string[]
  subject: string | null
  to: string[]
}

export type ICloudMailWriteResult = {
  detail: string | null
  outcome: MessageOutcome
}

const OUTCOMES: ReadonlySet<MessageOutcome> = new Set(["applied", "failed", "unverified"])

export function parseICloudMailReplyArgs(value: unknown): ICloudMailReplyArgs | null {
  if (!isRecord(value) || typeof value["body_html"] !== "string") return null
  return {
    body: value["body_html"],
    cc: stringList(value["cc"]),
    messageKey: replyTargetKey(value["message"]),
    replyAll: value["reply_all"] === true,
    subject: typeof value["subject"] === "string" ? value["subject"] : null,
    to: stringList(value["to"]),
  }
}

export function parseICloudMailDraftArgs(value: unknown): ICloudMailDraftArgs | null {
  if (!isRecord(value)) return null
  return {
    bcc: stringList(value["bcc"]),
    body: typeof value["body_html"] === "string" ? value["body_html"] : null,
    cc: stringList(value["cc"]),
    subject: typeof value["subject"] === "string" ? value["subject"] : null,
    to: stringList(value["to"]),
  }
}

// The server works out To and Cc for one message and Reply All setting, so a change needs a check.
export function staleReplyRecipients(
  value: ICloudMailReplyArgs | null,
  retained: ICloudMailReplyArgs
): string | null {
  return !value ||
    (value.messageKey === retained.messageKey && value.replyAll === retained.replyAll)
    ? null
    : "Click Check Recipients to see who this reply goes to, then approve."
}

export function icloudMailWriteResult(value: unknown): ICloudMailWriteResult | null {
  if (!isRecord(value) || !isOneOf(OUTCOMES, value["outcome"])) return null
  const detail = value["detail"] ?? null
  return isNullableString(detail) ? { detail, outcome: value["outcome"] } : null
}

function replyTargetKey(value: unknown): string | null {
  if (!isRecord(value)) return null
  const parts = ["mailbox_id", "folder", "uidvalidity", "uid"].map((key) => value[key])
  return parts.every((part) => typeof part === "string" || typeof part === "number")
    ? parts.join("\u0000")
    : null
}
