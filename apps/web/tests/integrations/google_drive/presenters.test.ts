// apps/web/tests/integrations/google_drive/presenters.test.ts

import { createElement } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import { beforeAll, describe, expect, it } from "vitest"

import { renderCustomToolCallRow } from "@/features/conversations/components/tool-rows/tool-call-row-registry"
import { loadIntegrationUiModules } from "@/integrations/registry"

const node = (content: string) => ({
  node: "praxis_untrusted",
  source_kind: "google_drive_file",
  source_ref: "doc1",
  content,
})
const file = {
  reference: {
    version: 1,
    entity_kind: "google_drive_file",
    account_id: "dana@example.com",
    file_id: "doc1",
    label: "Google Drive file",
  },
  name: node("Q3 plan"),
  file_type: "Google Doc",
  kind: "document",
  mime_type: node("application/vnd.google-apps.document"),
  owner: node("Kai"),
  modified_at: "2026-12-01T10:00:00Z",
  size_bytes: null,
  web_url: "https://docs.google.com/document/d/doc1/edit",
}

function render(name: string, data: unknown) {
  const row = renderCustomToolCallRow({
    activity: {
      id: "call",
      kind: "result",
      name,
      status: "completed",
      result: {
        results: [
          {
            provider_key: "google_drive",
            external_id: "dana@example.com",
            display_name: "dana@example.com",
            status: "success",
            data,
          },
        ],
      },
    },
    compact: false,
    defaultOpen: true,
    live: false,
    providerKey: "google_drive",
    ui: null,
  })
  return renderToStaticMarkup(createElement("div", null, row))
}

describe("Google Drive presenters", () => {
  beforeAll(async () => {
    await loadIntegrationUiModules(["google_drive"])
  })

  it("lists search results with a link to each file", () => {
    const html = render("google_drive_search_files", { files: [file], count: 1, has_more: false })
    expect(html).toContain("Q3 plan")
    expect(html).not.toMatch(/praxis_untrusted|source_ref/)
  })

  it("shows who a file is shared with", () => {
    const html = render("google_drive_get_file", {
      ...file,
      description: null,
      created_at: null,
      last_modified_by: null,
      visibility: "Anyone with the link can open it",
      shared_with: [
        { display_name: node("Kai"), email: "kai@example.com", role: "writer", type: "user" },
      ],
      shared_with_truncated: false,
    })
    expect(html).toContain("Editor")
  })

  it("renders file text and comments", () => {
    const html = render("google_drive_read_file", {
      name: file.name,
      web_url: file.web_url,
      text: node("# Plan\n\nRevenue **grew**."),
      truncated: false,
      total_bytes: 26,
      comments: [
        {
          id: "c1",
          author: node("Kai"),
          text: node("Check the totals"),
          resolved: false,
          replies: [],
        },
      ],
    })
    expect(html).toMatch(/<strong[^>]*>grew<\/strong>/)
    expect(html).toContain("Check the totals")
  })
})
