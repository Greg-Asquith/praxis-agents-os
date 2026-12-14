// apps/web/tests/integrations/google_drive/files.test.ts

import { describe, expect, it } from "vitest"

import { parseDriveFiles } from "@/integrations/google_drive/lib/files"

const node = (content: string) => ({
  node: "praxis_untrusted",
  source_kind: "google_drive_file",
  source_ref: "doc1",
  content,
})
const file = {
  name: node("Q3 plan"),
  file_type: "Google Doc",
  kind: "document",
  owner: null,
  modified_at: null,
  web_url: "https://docs.google.com/document/d/doc1/edit",
}
const page = (files: unknown[]) => ({ files, count: files.length, has_more: false })

describe("parseDriveFiles", () => {
  it("drops a link that isn't HTTP and keeps the file", () => {
    const parsed = parseDriveFiles(page([{ ...file, web_url: "javascript:alert(1)" }]))

    expect(parsed?.rows).toHaveLength(1)
    expect(parsed?.rows[0]?.["web_url"]).toBeNull()
  })

  it("refuses a page with a file of an unknown kind", () => {
    expect(parseDriveFiles(page([file, { ...file, kind: "script" }]))).toBeNull()
  })
})
