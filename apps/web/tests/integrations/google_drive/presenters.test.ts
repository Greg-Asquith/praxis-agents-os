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

  it("links the saved File and its Drive source", () => {
    const fileId = "0b7c3a52-5f1e-4c8d-9a3b-2d6e8f1a4c70"
    const html = render("google_drive_save_to_files", {
      reference: { version: 1, entity_kind: "file", entity_id: fileId, label: "Saved" },
      file_id: fileId,
      revision_id: "6f1d2c3b-4a5e-4f70-8b9c-0d1e2f3a4b5c",
      name: node("Q3 plan.docx"),
      content_type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      size_bytes: 2048,
      source: file,
    })
    expect(html).toContain(`/files?fileId=${fileId}`)
    expect(html).toContain(file.web_url)
  })

  it("links a created file", () => {
    const html = render("google_drive_create_file", {
      action: "create",
      outcome: "applied",
      file,
      candidates: [],
      error_code: null,
      detail: null,
    })
    expect(html).toContain(file.web_url)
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
