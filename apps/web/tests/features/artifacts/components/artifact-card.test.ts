// apps/web/tests/features/artifacts/components/artifact-card.test.ts
// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import {
  RouterContextProvider,
  createMemoryHistory,
  createRootRoute,
  createRouter,
} from "@tanstack/react-router"
import { act, createElement } from "react"
import { createRoot, type Root } from "react-dom/client"
import { afterEach, describe, expect, it, vi } from "vitest"

import { ArtifactCard } from "@/features/artifacts/components/artifact-card"
import type { ArtifactSummary } from "@/features/artifacts/types"
import { jsonResponse, stubFetch } from "../../../support/fetch-stub"

const SIGNED_URL = "https://usercontent.example.com/artifacts/view/artifact-1/version-1?sig=v2.a"

const artifact: ArtifactSummary = {
  id: "artifact-1",
  scope: "workspace",
  workspace_id: "workspace-1",
  is_published: false,
  can_manage_platform: false,
  can_edit: true,
  agent_id: null,
  conversation_id: null,
  run_id: null,
  current_version_id: "version-1",
  artifact_type: "html",
  title: "Weekly report",
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
  version_count: 2,
  is_live: false,
}

let root: Root | null = null

afterEach(() => {
  act(() => root?.unmount())
  root = null
  document.body.innerHTML = ""
  vi.unstubAllGlobals()
})

describe("ArtifactCard", () => {
  it("loads a page preview only when the card nears view, in a frame that runs no script", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
    let reveal: () => void = () => undefined
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(callback: (entries: { isIntersecting: boolean }[]) => void) {
          reveal = () => {
            callback([{ isIntersecting: true }])
          }
        }
        observe() {
          return undefined
        }
        disconnect() {
          return undefined
        }
      }
    )
    const fetchStub = stubFetch(() => jsonResponse({ url: SIGNED_URL, expires_at: "" }))
    const host = document.createElement("div")
    document.body.append(host)
    root = createRoot(host)
    const router = createRouter({
      history: createMemoryHistory(),
      routeTree: createRootRoute(),
    })

    act(() => {
      root?.render(
        createElement(RouterContextProvider, {
          router,
          children: createElement(QueryClientProvider, {
            client: new QueryClient(),
            children: createElement(ArtifactCard, { artifact }),
          }),
        })
      )
    })
    expect(fetchStub).not.toHaveBeenCalled()
    expect(host.querySelector("iframe")).toBeNull()

    act(() => {
      reveal()
    })
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 10))
    })
    const frame = host.querySelector("iframe")

    expect(frame?.getAttribute("src")).toBe(SIGNED_URL)
    expect(frame?.getAttribute("sandbox")).toBe("")
  })
})
