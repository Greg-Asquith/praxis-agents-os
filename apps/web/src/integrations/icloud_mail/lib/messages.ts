// apps/web/src/integrations/icloud_mail/lib/messages.ts

import { nodeText } from "@/components/tool-ui/untrusted-node"
import type { DataRow } from "@/components/ui/data-table-model"
import { isNonNegativeInteger, isRecord } from "@/lib/guards"

export type ICloudMessage = {
  hasAttachments: boolean
  mailboxId: string
  // The preview route's opaque ref: "{uidvalidity}-{uid}-{base64url folder}".
  messageKey: string
  receivedAt: string | null
  sender: string
  subject: string
  to: string
  unread: boolean
}

export type ICloudAttachment = {
  contentType: string
  inline: boolean
  name: string
  sizeBytes: number | null
}

export type ICloudMessageDetail = ICloudMessage & {
  attachments: ICloudAttachment[]
  body: string
  cc: string
  truncated: boolean
}

export function messageKey(folder: string, uidvalidity: number, uid: number): string {
  const binary = Array.from(new TextEncoder().encode(folder), (byte) =>
    String.fromCharCode(byte)
  ).join("")
  const encoded = btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "")
  return `${String(uidvalidity)}-${String(uid)}-${encoded}`
}

// Shows "Name <address>", or just the address when there is no distinct name.
function contact(value: unknown): string | null {
  if (!isRecord(value)) return null
  const address = nodeText(value["address"])
  if (address === null) return null
  const name = nodeText(value["name"])?.trim()
  return name && name !== address ? `${name} <${address}>` : address
}

function contacts(value: unknown): string | null {
  if (!Array.isArray(value)) return null
  const items = value.map(contact)
  return items.every((item) => item !== null) ? items.join(", ") : null
}

function message(value: unknown): ICloudMessage | null {
  if (!isRecord(value) || !isRecord(value["reference"])) return null
  const ref = value["reference"]
  const subject = nodeText(value["subject"])
  const sender = contact(value["sender"])
  const to = contacts(value["to"])
  const receivedAt = value["received_at"]
  if (
    ref["entity_kind"] !== "icloud_mail_message" ||
    typeof ref["mailbox_id"] !== "string" ||
    typeof ref["folder"] !== "string" ||
    !isNonNegativeInteger(ref["uidvalidity"]) ||
    !isNonNegativeInteger(ref["uid"]) ||
    subject === null ||
    sender === null ||
    to === null ||
    typeof value["unread"] !== "boolean" ||
    typeof value["has_attachments"] !== "boolean" ||
    (receivedAt !== null && typeof receivedAt !== "string")
  )
    return null
  return {
    hasAttachments: value["has_attachments"],
    mailboxId: ref["mailbox_id"],
    messageKey: messageKey(ref["folder"], ref["uidvalidity"], ref["uid"]),
    receivedAt: receivedAt ?? null,
    sender,
    subject,
    to,
    unread: value["unread"],
  }
}

function attachment(value: unknown): ICloudAttachment | null {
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

export function searchMessages(value: unknown): ICloudMessage[] | null {
  if (!isRecord(value) || !Array.isArray(value["messages"])) return null
  const messages = value["messages"].map(message)
  return messages.every((item) => item !== null) ? messages : null
}

export function readMessage(value: unknown): ICloudMessageDetail | null {
  const summary = message(value)
  if (
    !summary ||
    !isRecord(value) ||
    !Array.isArray(value["attachments"]) ||
    typeof value["truncated"] !== "boolean"
  )
    return null
  const body = nodeText(value["body"])
  const cc = contacts(value["cc"])
  const attachments = value["attachments"].map(attachment)
  if (
    body === null ||
    cc === null ||
    !attachments.every((item): item is ICloudAttachment => item !== null)
  )
    return null
  return { ...summary, attachments, body, cc, truncated: value["truncated"] }
}

const SPECIAL_USE_LABELS: Record<string, string> = {
  archive: "Archive",
  drafts: "Drafts",
  inbox: "Inbox",
  junk: "Junk",
  sent: "Sent",
  trash: "Trash",
}

export function folderRows(value: unknown): DataRow[] | null {
  if (!isRecord(value) || !Array.isArray(value["folders"])) return null
  const rows: DataRow[] = []
  for (const item of value["folders"]) {
    if (!isRecord(item) || typeof item["name"] !== "string") return null
    const use = item["special_use"]
    const unread = item["unread_count"]
    const total = item["total_count"]
    if (
      (use !== null && (typeof use !== "string" || !(use in SPECIAL_USE_LABELS))) ||
      !isNonNegativeInteger(unread) ||
      !isNonNegativeInteger(total)
    )
      return null
    rows.push({
      name: item["name"],
      special_use: use === null ? "" : (SPECIAL_USE_LABELS[use] ?? ""),
      unread_count: unread,
      total_count: total,
    })
  }
  return rows
}
