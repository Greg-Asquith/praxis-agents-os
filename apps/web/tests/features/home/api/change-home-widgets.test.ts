// apps/web/tests/features/home/api/change-home-widgets.test.ts
// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, createElement } from "react"
import { createRoot, type Root } from "react-dom/client"
import { afterEach, beforeEach, expect, it, vi } from "vitest"

import { useChangeHomeWidgetsMutation } from "@/features/home/api/change-home-widgets"
import { homeWidgetQueryKeys } from "@/features/home/api/list-home-widgets"
import type { WidgetLayoutChange } from "@/features/home/widget-layout"
import { jsonResponse, stubFetch } from "../../../support/fetch-stub"

const choice: WidgetLayoutChange = {
  type: "choose",
  artifactId: "a",
  key: "visits",
  option: "month",
}
let root: Root
let saves: number

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
  saves = 0
  stubFetch(() => {
    saves += 1
    return jsonResponse({ items: [], max_items: 12, source: "member", has_workspace_default: true })
  })
})

afterEach(() => {
  act(() => {
    root.unmount()
  })
  vi.unstubAllGlobals()
})

async function save(source: "workspace" | "member", change: WidgetLayoutChange) {
  const client = new QueryClient()
  client.setQueryData(homeWidgetQueryKeys.list(), {
    items: [{ artifact_id: "a", size: "small", options: {}, refresh_minutes: null }],
    source,
  })
  let run: ((change: WidgetLayoutChange) => Promise<void>) | undefined
  function Probe() {
    run = useChangeHomeWidgetsMutation().mutateAsync
    return null
  }
  root = createRoot(document.createElement("div"))
  act(() => {
    root.render(createElement(QueryClientProvider, { client, children: createElement(Probe) }))
  })
  await act(async () => {
    await run?.(change)
  })
}

it("keeps a person on the workspace default when they only use a switch", async () => {
  await save("workspace", choice)
  expect(saves).toBe(0)
})

it.each([
  ["workspace", { type: "resize", artifactId: "a", size: "wide" }],
  ["member", choice],
] as const)("saves for someone on the %s layout", async (source, change) => {
  await save(source, change)
  expect(saves).toBe(1)
})
