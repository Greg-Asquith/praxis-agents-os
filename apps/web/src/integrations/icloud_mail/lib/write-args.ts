// apps/web/src/integrations/icloud_mail/lib/write-args.ts

import type { FanOutDetail } from "@/components/tool-ui/fan-out-shell"
import type { MessageOutcome } from "@/components/tool-ui/message-outcome"
import { compactDetails } from "@/integrations/tool-details"
import { isNullableString, isOneOf, isRecord } from "@/lib/guards"

export type ICloudMailSendArgs = {
  bcc: string[]
  body: string
  cc: string[]
  subject: string
  to: string[]
}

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

export function parseICloudMailSendArgs(value: unknown): ICloudMailSendArgs | null {
  if (
    !isRecord(value) ||
    !isStringList(value["to"]) ||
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

export function parseICloudMailReplyArgs(value: unknown): ICloudMailReplyArgs | null {
  if (!isRecord(value) || typeof value["body_html"] !== "string") return null
  return {
    body: value["body_html"],
    cc: stringList(value["cc"]),
    messageKey: messageKey(value["message"]),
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

/** The recipients were worked out for another message or setting, so the approver must update them. */
export function staleReplyRecipients(
  value: ICloudMailReplyArgs | null,
  retained: ICloudMailReplyArgs
): string | null {
  if (!value) return null
  const sameReply = value.messageKey === retained.messageKey && value.replyAll === retained.replyAll
  const sameTo =
    value.to.length === retained.to.length &&
    value.to.every((address, index) => address === retained.to[index])
  return sameReply || !sameTo
    ? null
    : "To and Cc were set for the original message and Reply All setting. Update them before approving."
}

export function icloudMailWriteResult(value: unknown): ICloudMailWriteResult | null {
  if (!isRecord(value) || !isOneOf(OUTCOMES, value["outcome"])) return null
  const detail = value["detail"] ?? null
  return isNullableString(detail) ? { detail, outcome: value["outcome"] } : null
}

export function icloudMailRecipientRows(args: { bcc?: string[]; cc: string[]; to: string[] }) {
  return compactDetails([
    args.to.length > 0 ? { label: "To", value: args.to.join(", ") } : null,
    args.cc.length > 0 ? { label: "Cc", value: args.cc.join(", ") } : null,
    args.bcc?.length ? { label: "Bcc", value: args.bcc.join(", ") } : null,
  ])
}

// The subject follows To so the card summary reads like an email header.
export function icloudMailWriteDetails(
  args: (ICloudMailDraftArgs | ICloudMailReplyArgs | ICloudMailSendArgs) | null
): FanOutDetail[] {
  if (!args) return []
  const [to, ...rest] = icloudMailRecipientRows(args)
  return compactDetails([
    to ?? null,
    args.subject ? { label: "Subject", value: args.subject } : null,
    ...rest,
  ])
}

function messageKey(value: unknown): string | null {
  if (!isRecord(value)) return null
  const parts = ["mailbox_id", "folder", "uidvalidity", "uid"].map((key) => value[key])
  return parts.every((part) => typeof part === "string" || typeof part === "number")
    ? parts.join("\u0000")
    : null
}

function isStringList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string")
}

function stringList(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : []
}
