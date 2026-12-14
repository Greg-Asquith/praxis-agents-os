// apps/web/tests/integrations/google_drive/write-request.test.ts

import { describe, expect, it } from "vitest"

import { parseDriveWriteRequest } from "@/integrations/google_drive/lib/write-request"

describe("parseDriveWriteRequest", () => {
  it("names a copy and places it as Google Drive will without a title or folder", () => {
    const request = parseDriveWriteRequest("google_drive_copy_file", {
      file: { label: "Q4 Plan", mime_type: "application/vnd.google-apps.document" },
    })

    expect(request).toMatchObject({
      kind: "document",
      location: "Original's folder",
      title: "Copy of Q4 Plan",
    })
  })

  it("says what a new spreadsheet starts with and refuses an unknown kind", () => {
    const create = (args: Record<string, unknown>) =>
      parseDriveWriteRequest("google_drive_create_file", { title: "Budget", ...args })

    expect(create({ kind: "spreadsheet", text: "a,b" })?.summary).toBe(
      "New Google Sheet · Starts with CSV rows"
    )
    expect(create({ kind: "folder" })).toMatchObject({
      location: "My Drive",
      summary: "New Folder",
    })
    expect(create({ kind: "script" })).toBeNull()
  })
})
