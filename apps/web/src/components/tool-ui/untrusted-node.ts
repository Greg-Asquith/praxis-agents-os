// apps/web/src/components/tool-ui/untrusted-node.ts

import { isRecord } from "@/lib/guards"

export type UntrustedNode = {
  node: "praxis_untrusted"
  source_kind: string
  source_ref: string
  content: string
}

export function isUntrustedNode(value: unknown): value is UntrustedNode {
  return (
    isRecord(value) &&
    value["node"] === "praxis_untrusted" &&
    typeof value["source_kind"] === "string" &&
    typeof value["source_ref"] === "string" &&
    typeof value["content"] === "string"
  )
}

export function nodeText(value: unknown): string | null {
  if (typeof value === "string") {
    return value
  }
  return isUntrustedNode(value) ? value.content : null
}

// Shows "Name <address>", or just the address when there is no distinct name.
export function contactLabel(value: unknown): string | null {
  if (!isRecord(value)) return null
  const address = nodeText(value["address"])
  if (address === null) return null
  const name = nodeText(value["name"])?.trim()
  return name && name !== address ? `${name} <${address}>` : address
}
