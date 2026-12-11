// apps/web/tests/features/files/components/file-content-view.test.ts

import { createElement } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it } from "vitest"

import { FileContentView } from "@/features/files/components/file-content-view"
import { EMAIL_PREVIEW_FRAME_PATH } from "@/lib/frame-messages"

describe("FileContentView", () => {
  it("shows HTML without a stored revision through the script-free preview page", () => {
    const markup = renderToStaticMarkup(
      createElement(FileContentView, {
        content: "<script>document.body.textContent = 'Rendered'</script>",
        mediaType: "text/html",
        name: "partial.html",
      })
    )

    expect(markup).toContain(`src="${EMAIL_PREVIEW_FRAME_PATH}"`)
    expect(markup).not.toContain("srcdoc")
    expect(markup).not.toContain("allow-same-origin")
  })
})
