// apps/web/tests/features/conversations/components/tools/home/widget-tool-row.test.ts
// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, createElement } from "react"
import { createRoot, type Root } from "react-dom/client"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { widgetToolPresenter } from "@/features/conversations/components/tools/home/widget-tool-presenter"
import type { ToolActivity } from "@/features/conversations/message-parts"
import { getJsonRequestBody, jsonResponse, stubFetch } from "../../../../../support/fetch-stub"

type Entry = { artifact_id: string; size: string }

const RESULT = { artifact_id: "launch", version_id: "v2", title: "Launch", size: "large" }

let root: Root
let onHome: Entry[]
let sent: { method: string; body: unknown }[]

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
  Object.defineProperty(document, "fonts", {
    configurable: true,
    value: Object.assign(new EventTarget(), { [Symbol.iterator]: () => [].values() }),
  })
  onHome = []
  sent = []
  stubFetch((input, init) => {
    const path = new URL(input instanceof Request ? input.url : input).pathname
    if (path.endsWith("/view-url")) {
      return jsonResponse({ url: `https://usercontent.example.com${path}`, expires_at: "" })
    }
    if (init?.method === "POST") {
      const body = getJsonRequestBody(init) as { artifact_id: string }
      sent.push({ method: "POST", body })
      onHome = [...onHome, { artifact_id: body.artifact_id, size: "large" }]
    }
    if (init?.method === "PUT") {
      const body = getJsonRequestBody(init) as { items: Entry[] }
      sent.push({ method: "PUT", body })
      onHome = body.items
    }
    return jsonResponse({
      items: onHome.map((entry) => ({
        ...entry,
        can_edit: true,
        conversation_id: null,
        current_version_id: "v2",
        title: entry.artifact_id,
      })),
      max_items: 12,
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

async function mount(name: string) {
  const activity: ToolActivity = {
    id: "tool-1",
    kind: "result",
    name,
    status: "completed",
    args: {},
    result: RESULT,
  }
  expect(widgetToolPresenter.matches(activity)).toBe(true)
  const host = document.createElement("div")
  document.body.append(host)
  root = createRoot(host)
  act(() => {
    root.render(
      createElement(QueryClientProvider, {
        client: new QueryClient(),
        children: widgetToolPresenter.render({
          activity,
          compact: false,
          defaultOpen: false,
          live: false,
          providerKey: null,
        }),
      })
    )
  })
  await settle()
}

function button(label: RegExp) {
  return [...document.querySelectorAll("button")].find((item) =>
    label.test(item.getAttribute("aria-label") ?? item.textContent)
  )
}

async function click(label: RegExp) {
  act(() => {
    button(label)?.click()
  })
  await settle()
  await settle()
}

describe("widget tool row", () => {
  it("runs the widget only once the row is open, then adds it to Home", async () => {
    await mount("create_widget")
    expect(document.querySelector("iframe")).toBeNull()

    await click(/^Expand/)
    expect(document.querySelector("iframe")?.src).toContain("/launch/versions/v2/")

    await click(/^Add To Home/)
    expect(sent).toEqual([{ method: "POST", body: { artifact_id: "launch" } }])
    expect(button(/^Remove From Home/)).toBeDefined()
  })

  it("changes the size on Home only when the person asks", async () => {
    onHome = [
      { artifact_id: "other", size: "wide" },
      { artifact_id: "launch", size: "small" },
    ]
    await mount("update_widget")
    await click(/^Expand/)
    expect(sent).toEqual([])

    await click(/On Home$/)
    expect(sent).toEqual([
      {
        method: "PUT",
        body: {
          items: [
            { artifact_id: "other", size: "wide" },
            { artifact_id: "launch", size: "large" },
          ],
        },
      },
    ])
    expect(button(/On Home$/)).toBeUndefined()
  })

  it("refuses a result with a size it can't draw", () => {
    root = createRoot(document.createElement("div"))
    expect(
      widgetToolPresenter.matches({
        id: "tool-1",
        kind: "result",
        name: "create_widget",
        status: "completed",
        result: { ...RESULT, size: "huge" },
      })
    ).toBe(false)
  })
})
