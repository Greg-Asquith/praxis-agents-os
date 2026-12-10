// apps/web/tests/integrations/icloud_mail/presenters.test.ts

import { createElement, type ReactNode } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { describe, expect, it } from "vitest"

import type { ToolActivity } from "@/integrations/contract"
import { messageKey } from "@/integrations/icloud_mail/lib/messages"
import { icloudMailFoldersPresenter } from "@/integrations/icloud_mail/presenters/folders"
import { icloudMailReadPresenter } from "@/integrations/icloud_mail/presenters/read"
import { icloudMailSearchPresenter } from "@/integrations/icloud_mail/presenters/search"

const NODE = (content: string) => ({
  node: "praxis_untrusted" as const,
  source_kind: "icloud_mail_message",
  source_ref: "7-42-SU5CT1g",
  content,
})

const REFERENCE = {
  version: 1,
  entity_kind: "icloud_mail_message",
  label: "Invoice",
  mailbox_id: "owner@icloud.com",
  folder: "INBOX",
  uidvalidity: 7,
  uid: 42,
}

const MESSAGE = {
  reference: REFERENCE,
  subject: NODE("Invoice 1042"),
  sender: { name: NODE("Billing"), address: NODE("billing@supplier.example") },
  to: [{ name: NODE(""), address: NODE("owner@icloud.com") }],
  received_at: "2026-12-09T09:30:00+00:00",
  unread: true,
  has_attachments: true,
  size_bytes: 2048,
}

describe("iCloud Mail tool presenters", () => {
  it("matches the API's preview key for folders with non-ASCII names", () => {
    // The API's message_key gives these exact values; a mismatch breaks every preview.
    expect(messageKey("INBOX", 7, 42)).toBe("7-42-SU5CT1g")
    expect(messageKey("Entwürfe/Rechnungen?", 7, 42)).toBe("7-42-RW50d8O8cmZlL1JlY2hudW5nZW4_")
  })

  it("renders search results as unread message rows", () => {
    const html = render(
      icloudMailSearchPresenter.render(
        props("icloud_mail_search_messages", {
          folder: "INBOX",
          messages: [MESSAGE],
          count: 1,
          next_before_uid: null,
        })
      )
    )

    expect(html).toContain("Invoice 1042")
    expect(html).toContain("Unread")
    expect(html).not.toContain("praxis_untrusted")
  })

  it("renders a read message with its attachments", () => {
    const html = render(
      icloudMailReadPresenter.render(
        props("icloud_mail_read_message", {
          ...MESSAGE,
          cc: [],
          body: NODE("Your invoice is attached."),
          truncated: false,
          attachments: [
            {
              name: NODE("invoice.pdf"),
              content_type: "application/pdf",
              size_bytes: 9,
              is_inline: false,
            },
          ],
        })
      )
    )

    expect(html).toContain("Your invoice is attached.")
    expect(html).toContain("invoice.pdf")
  })

  it("renders folders as a table", () => {
    const html = render(
      icloudMailFoldersPresenter.render(
        props("icloud_mail_list_folders", {
          folders: [{ name: "INBOX", special_use: "inbox", total_count: 2, unread_count: 1 }],
        })
      )
    )

    expect(html).toContain("INBOX")
  })
})

function props(name: string, data: unknown) {
  const activity: ToolActivity = {
    id: `${name}-1`,
    kind: "result",
    name,
    status: "completed",
    args: {},
    result: {
      results: [
        {
          provider_key: "icloud_mail",
          display_name: "owner@icloud.com",
          external_id: "owner@icloud.com",
          status: "success",
          data,
          error_message: null,
        },
      ],
    },
  }
  return { activity, compact: false, defaultOpen: true, live: false, providerKey: "icloud_mail" }
}

function render(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } })
  return renderToStaticMarkup(
    createElement(QueryClientProvider, { client }, createElement("div", null, node))
  )
}
