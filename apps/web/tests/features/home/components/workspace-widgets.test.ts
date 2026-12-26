// apps/web/tests/features/home/components/workspace-widgets.test.ts
// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, createElement } from "react"
import { createRoot, type Root } from "react-dom/client"
import { afterEach, beforeEach, expect, it, vi } from "vitest"

import { WorkspaceWidgets } from "@/features/home/components/workspace-widgets"
import type { WidgetSource } from "@/lib/widgets"
import { jsonResponse, stubFetch } from "../../../support/fetch-stub"

const SOURCE: WidgetSource = {
  key: "visits",
  label: "Visits Report",
  provider_key: "test_provider",
  account_label: "Example site",
  details: [],
  refresh_minutes: 60,
  switch_label: null,
  options: [],
}

let root: Root
let requested: URL[]
// Holds each widget's details until the test lets them go.
let releaseDetails: () => void

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
  Object.defineProperty(document, "fonts", {
    configurable: true,
    value: Object.assign(new EventTarget(), { [Symbol.iterator]: () => [].values() }),
  })
  requested = []
  const details = new Promise<void>((resolve) => {
    releaseDetails = resolve
  })
  stubFetch(async (input) => {
    const url = new URL(input instanceof Request ? input.url : input)
    requested.push(url)
    if (url.pathname.endsWith("/view-url")) {
      return jsonResponse({ url: `https://usercontent.example.com${url.pathname}`, expires_at: "" })
    }
    if (url.pathname.endsWith("/home/widgets")) {
      return jsonResponse({
        items: [],
        max_items: 12,
        source: "member",
        has_workspace_default: false,
      })
    }
    if (url.pathname.endsWith("/artifacts/")) {
      return jsonResponse({
        items: ["a", "b", "c"].map((id) => ({
          id,
          artifact_type: "widget",
          title: id,
          updated_at: "2026-03-02T09:00:00Z",
        })),
        total: 3,
        limit: 20,
        offset: 0,
      })
    }
    await details
    const id = url.pathname.split("/").at(-1) ?? ""
    return jsonResponse({
      id,
      title: id,
      current_version_id: `${id}-v1`,
      versions: [
        {
          id: `${id}-v1`,
          live_settings: {
            size: "small",
            slots: [],
            sources: id === "c" ? [SOURCE] : [],
            prompts: [],
          },
        },
      ],
    })
  })
})

afterEach(() => {
  act(() => {
    root.unmount()
  })
  document.body.innerHTML = ""
  vi.unstubAllGlobals()
})

async function settle() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 10))
  })
}

async function toggle(title: string) {
  const row = [...document.querySelectorAll<HTMLElement>("button[aria-expanded]")].find((item) =>
    item.textContent.startsWith(title)
  )
  if (!row) throw new Error(`No row for ${title}`)
  act(() => {
    row.click()
  })
  await settle()
}

const panelButtons = () => document.querySelectorAll("li [id] button")

it("runs a widget only while its row is open, and offers it once what it reads is known", async () => {
  const host = document.createElement("div")
  document.body.append(host)
  root = createRoot(host)
  act(() => {
    root.render(
      createElement(QueryClientProvider, {
        client: new QueryClient(),
        children: createElement(WorkspaceWidgets),
      })
    )
  })
  await settle()

  const list = requested.find((url) => url.pathname.endsWith("/artifacts/"))
  expect(list?.searchParams.get("artifact_type")).toBe("widget")
  expect(list?.searchParams.get("scope")).toBe("workspace")
  expect(document.querySelectorAll("iframe")).toHaveLength(0)

  await toggle("a")
  expect(panelButtons()).toHaveLength(0)
  releaseDetails()
  await settle()
  await settle()
  expect(panelButtons()).toHaveLength(1)

  await toggle("b")
  await settle()
  const frames = [...document.querySelectorAll("iframe")]
  expect(frames.map((frame) => frame.title)).toEqual(["b"])

  // A widget that reads an account has nothing to show before it is on Home.
  await toggle("c")
  await settle()
  expect(document.querySelectorAll("iframe")).toHaveLength(0)
  expect(document.querySelector("li [id] section button")?.textContent).toBe("Add To Home")
})
