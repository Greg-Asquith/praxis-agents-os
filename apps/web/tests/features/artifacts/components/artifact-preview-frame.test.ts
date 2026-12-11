// apps/web/tests/features/artifacts/components/artifact-preview-frame.test.ts
// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, createElement } from "react"
import { createRoot, type Root } from "react-dom/client"
import { afterEach, describe, expect, it, vi } from "vitest"

import { ArtifactPreviewFrame } from "@/features/artifacts/components/artifact-preview-frame"
import { apiRequest } from "@/lib/api/client"

vi.mock(import("@/lib/api/client"), async (importOriginal) => ({
  ...(await importOriginal()),
  apiRequest: vi.fn(),
}))

let root: Root | null = null

afterEach(() => {
  act(() => root?.unmount())
  root = null
  document.body.innerHTML = ""
  vi.useRealTimers()
})

describe("ArtifactPreviewFrame", () => {
  it("frames the signed view in an opaque-origin sandbox and never reloads it", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "setInterval", "Date"] })
    const signedUrl = "https://usercontent.example.com/artifacts/view/artifact-1/version-1?sig=v2.a"
    vi.mocked(apiRequest).mockResolvedValue({ url: signedUrl, expires_at: "2026-12-11T10:05:00Z" })
    const host = document.createElement("div")
    document.body.append(host)
    root = createRoot(host)

    act(() => {
      root?.render(
        createElement(
          QueryClientProvider,
          { client: new QueryClient() },
          createElement(ArtifactPreviewFrame, {
            artifactId: "artifact-1",
            artifactType: "html",
            content: {
              content: "<script>document.title = 'Report'</script>",
              content_type: "text/html",
              download_url: null,
              size_bytes: 42,
            },
            title: "Report",
            versionId: "version-1",
          })
        )
      )
    })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10)
    })
    const frame = host.querySelector("iframe")

    expect(apiRequest).toHaveBeenCalledWith("/artifacts/artifact-1/versions/version-1/view-url")
    expect(frame?.getAttribute("src")).toBe(signedUrl)
    expect(frame?.hasAttribute("srcdoc")).toBe(false)
    expect(frame?.getAttribute("sandbox")?.split(" ").sort()).toEqual([
      "allow-downloads",
      "allow-modals",
      "allow-popups",
      "allow-popups-to-escape-sandbox",
      "allow-scripts",
    ])

    await act(async () => {
      await vi.advanceTimersByTimeAsync(60 * 60 * 1000)
    })
    expect(apiRequest).toHaveBeenCalledTimes(1)
    expect(host.querySelector("iframe")).toBe(frame)
  })
})
