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
})
