// apps/web/tests/features/home/components/home-widgets.test.ts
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
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { HomeWidgets } from "@/features/home/components/home-widgets"
import type { HomeWidget } from "@/features/home/types"
import { getJsonRequestBody, jsonResponse, stubFetch } from "../../../support/fetch-stub"

type Entry = Pick<HomeWidget, "artifact_id" | "size"> &
  Partial<Pick<HomeWidget, "options" | "refresh_minutes">>

let root: Root
let saved: Entry[]
let source: "workspace" | "member"
// Each save waits here until the test answers it.
let saves: { body: Entry[]; answer: (response?: Response) => Promise<void> }[]

function layoutResponse() {
  return jsonResponse({
    items: saved.map((entry) => ({
      options: {},
      refresh_minutes: null,
      ...entry,
      can_edit: true,
      conversation_id: null,
      current_version_id: `${entry.artifact_id}-v1`,
      title: entry.artifact_id,
      slots: [],
      sources: [],
      prompts: [],
    })),
    max_items: 12,
    source,
    has_workspace_default: source === "workspace",
  })
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
  Object.defineProperty(document, "fonts", {
    configurable: true,
    value: Object.assign(new EventTarget(), { [Symbol.iterator]: () => [].values() }),
  })
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      private readonly callback: (entries: { isIntersecting: boolean }[]) => void
      constructor(callback: (entries: { isIntersecting: boolean }[]) => void) {
        this.callback = callback
      }
      observe() {
        this.callback([{ isIntersecting: true }])
      }
      disconnect() {
        return undefined
      }
    }
  )
  saved = ["a", "b", "c"].map((id) => ({ artifact_id: id, size: "small" }))
  saves = []
  source = "member"
  stubFetch((input, init) => {
    const path = new URL(input instanceof Request ? input.url : input).pathname
    if (path.endsWith("/view-url")) {
      return jsonResponse({ url: `https://usercontent.example.com${path}`, expires_at: "" })
    }
    if (init?.method !== "PUT") {
      return layoutResponse()
    }
    const { items } = getJsonRequestBody(init) as { items: Entry[] }
    return new Promise((resolve) => {
      saves.push({
        body: items,
        answer: async (response) => {
          if (!response) {
            saved = items
          }
          resolve(response ?? layoutResponse())
          await settle()
        },
      })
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

async function mount() {
  const host = document.createElement("div")
  document.body.append(host)
  root = createRoot(host)
  const router = createRouter({
    history: createMemoryHistory({ initialEntries: ["/"] }),
    routeTree: createRootRoute(),
  })
  act(() => {
    root.render(
      createElement(RouterContextProvider, {
        router,
        children: createElement(QueryClientProvider, {
          client: new QueryClient(),
          children: createElement(HomeWidgets, { canSetDefault: false }),
        }),
      })
    )
  })
  // The layout, then each widget's signed page.
  await settle()
  await settle()
}

function card(id: string) {
  const found = [...document.querySelectorAll("li")].find(
    (item) => item.querySelector("h3")?.textContent === id
  )
  if (!found) throw new Error(`No card for ${id}`)
  return found
}

function shownOrder() {
  return [...document.querySelectorAll("li")]
    .toSorted((one, other) => Number(one.style.order) - Number(other.style.order))
    .map((item) => item.querySelector("h3")?.textContent)
    .join("")
}

async function drag(id: string, targetId: string) {
  const fire = (target: Element | null, type: string) => {
    const event = new Event(type, { bubbles: true, cancelable: true })
    Object.assign(event, { dataTransfer: { setData: () => undefined } })
    act(() => {
      target?.dispatchEvent(event)
    })
  }
  fire(card(id).querySelector("header"), "dragstart")
  fire(card(targetId), "dragover")
  fire(card(targetId), "drop")
  await settle()
}

describe("HomeWidgets", () => {
  it("reorders without moving a frame in the page, which would reload it", async () => {
    await mount()
    const list = document.querySelector("ul")
    if (!list) throw new Error("No widgets were drawn")
    expect(list.querySelectorAll("iframe")).toHaveLength(3)
    const moved: MutationRecord[] = []
    const observer = new MutationObserver((records) => moved.push(...records))
    observer.observe(list, { childList: true, subtree: true })

    await drag("a", "c")
    expect(shownOrder()).toBe("bca")
    await saves[0]?.answer()

    expect(shownOrder()).toBe("bca")
    observer.disconnect()
    expect(moved).toEqual([])
  })

  it("saves changes one at a time, each on top of the last saved layout", async () => {
    const kept = { options: { visits: "month" }, refresh_minutes: 60 }
    saved = saved.map((entry) => (entry.artifact_id === "b" ? { ...entry, ...kept } : entry))
    await mount()
    await drag("a", "c")
    await drag("c", "b")
    expect(shownOrder()).toBe("cba")
    expect(saves).toHaveLength(1)

    // Another tab's widget comes back with the first answer.
    const first = saves[0]
    if (!first) throw new Error("Nothing was saved")
    // The API replaces the whole list, so a rate or choice left out here would be lost.
    expect(first.body[0]).toMatchObject({ artifact_id: "b", ...kept })
    saved = [...first.body, { artifact_id: "d", size: "small" }]
    await first.answer(layoutResponse())
    expect(saves[1]?.body.map((entry) => entry.artifact_id)).toEqual(["c", "b", "a", "d"])
    await saves[1]?.answer()
    expect(shownOrder()).toBe("cbad")
  })

  it("goes back to the saved layout when a change is refused", async () => {
    await mount()
    saved = saved.filter((entry) => entry.artifact_id !== "b")
    await drag("a", "c")
    await saves[0]?.answer(jsonResponse({ detail: "Not available" }, { status: 400 }))
    expect(shownOrder()).toBe("ac")
    expect(document.querySelector('[role="alert"]')).not.toBeNull()
  })
})
