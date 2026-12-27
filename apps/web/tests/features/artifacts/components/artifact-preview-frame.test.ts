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
  vi.mocked(apiRequest).mockReset()
  act(() => root?.unmount())
  root = null
  document.body.innerHTML = ""
  vi.useRealTimers()
})

const PLAIN_SANDBOX = [
  "allow-downloads",
  "allow-modals",
  "allow-popups",
  "allow-popups-to-escape-sandbox",
  "allow-scripts",
]

describe("ArtifactPreviewFrame", () => {
  // A version that reads data gets the narrow sandbox, which has no way out for what it reads.
  it.each([
    { name: "a plain page", live_settings: null, sandbox: PLAIN_SANDBOX },
    {
      name: "a page that shows live data",
      live_settings: {
        slots: [{ key: "orders", description: "Orders" }],
        sources: [],
        prompts: [],
      },
      sandbox: ["allow-scripts"],
    },
  ])("frames $name in its own sandbox and never reloads it", async ({ live_settings, sandbox }) => {
    vi.useFakeTimers({ toFake: ["setTimeout", "setInterval", "Date"] })
    // jsdom has no font set, which the frame of a live page listens to.
    Object.defineProperty(document, "fonts", {
      configurable: true,
      value: Object.assign(new EventTarget(), { [Symbol.iterator]: () => [].values() }),
    })
    const signedUrl = "https://usercontent.example.com/artifacts/view/artifact-1/version-1?sig=v2.a"
    const viewUrlPath = "/artifacts/artifact-1/versions/version-1/view-url"
    vi.mocked(apiRequest).mockImplementation((path) =>
      Promise.resolve(
        path === viewUrlPath
          ? { url: signedUrl, expires_at: "2026-12-11T10:05:00Z" }
          : { id: "artifact-1", versions: [{ id: "version-1", live_settings }] }
      )
    )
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
    const viewUrlCalls = () =>
      vi.mocked(apiRequest).mock.calls.filter(([path]) => path === viewUrlPath)

    expect(frame?.getAttribute("src")).toBe(signedUrl)
    expect(frame?.hasAttribute("srcdoc")).toBe(false)
    expect(frame?.getAttribute("sandbox")?.split(" ").sort()).toEqual(sandbox)

    await act(async () => {
      await vi.advanceTimersByTimeAsync(60 * 60 * 1000)
    })
    expect(viewUrlCalls()).toHaveLength(1)
    expect(host.querySelector("iframe")).toBe(frame)
  })
})
