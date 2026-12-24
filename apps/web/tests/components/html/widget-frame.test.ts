// apps/web/tests/components/html/widget-frame.test.ts
// @vitest-environment jsdom

import { QueryClient, QueryClientProvider, queryOptions } from "@tanstack/react-query"
import {
  RouterContextProvider,
  createMemoryHistory,
  createRootRoute,
  createRouter,
} from "@tanstack/react-router"
import { act, createElement } from "react"
import { createRoot, type Root } from "react-dom/client"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { WidgetFrame } from "@/components/html/widget-frame"
import type { WidgetData, WidgetSize } from "@/lib/widgets"

const viewUrlQuery = queryOptions({
  queryKey: ["widget-view-url"] as readonly unknown[],
  queryFn: () => Promise.resolve({ url: "", expires_at: "" }),
  staleTime: Infinity,
})
const activation = { isActive: false }
const readData = vi.fn<(key: string) => Promise<WidgetData>>()
const SLOTS = [{ key: "orders", description: "Open orders" }]
const PROMPTS = [{ key: "review", text: "Review the open orders", agent_id: "agent-1" }]
let root: Root
let client: QueryClient
let now: number

beforeEach(() => {
  // jsdom has no font set.
  Object.defineProperty(document, "fonts", {
    configurable: true,
    value: Object.assign(new EventTarget(), { [Symbol.iterator]: () => [].values() }),
  })
  now = 100_000
  vi.spyOn(performance, "now").mockImplementation(() => now)
  Object.defineProperty(navigator, "userActivation", { configurable: true, value: activation })
  activation.isActive = false
  client = new QueryClient()
  readData.mockReset()
})

afterEach(() => {
  act(() => {
    root.unmount()
  })
  document.body.innerHTML = ""
  document.documentElement.className = ""
  vi.restoreAllMocks()
})

function setUrl(url: string) {
  client.setQueryData(viewUrlQuery.queryKey, { url, expires_at: "" })
}

async function mount() {
  setUrl("https://usercontent.example.com/one")
  const router = createRouter({
    history: createMemoryHistory({ initialEntries: ["/"] }),
    routeTree: createRootRoute(),
  })
  const host = document.createElement("div")
  document.body.append(host)
  root = createRoot(host)
  const render = async (size: WidgetSize) => {
    await act(async () => {
      root.render(
        createElement(RouterContextProvider, {
          router,
          children: createElement(QueryClientProvider, {
            client,
            children: createElement(WidgetFrame, {
              readData,
              settings: { size, slots: SLOTS, prompts: PROMPTS },
              title: "Launch",
              viewUrlQuery,
            }),
          }),
        })
      )
      await Promise.resolve()
    })
  }
  await render("small")
  return { host, render, router }
}

function currentFrame(host: HTMLElement) {
  const frame = host.querySelector("iframe")
  const frameWindow = frame?.contentWindow
  if (!frame || !frameWindow) throw new Error("The widget frame did not render")
  let port: unknown
  const post = vi.spyOn(frameWindow, "postMessage").mockImplementation((...args: unknown[]) => {
    port = Array.isArray(args[2]) ? args[2][0] : undefined
  })
  const announce = (source: Window) => {
    window.dispatchEvent(new MessageEvent("message", { data: { type: "app-frame-ready" }, source }))
  }
  const connect = () => {
    announce(frameWindow)
    if (!(port instanceof MessagePort)) throw new Error("The frame got no port")
    const widgetPort = port
    const received: Record<string, unknown>[] = []
    widgetPort.onmessage = (event) => {
      received.push(event.data as Record<string, unknown>)
    }
    const send = async (data?: unknown) => {
      await act(async () => {
        if (data) widgetPort.postMessage(data)
        await new Promise((resolve) => setTimeout(resolve, 10))
      })
    }
    return { received, send }
  }
  return { announce, connect, frame, frameWindow, post }
}

const externalLink = { type: "open_link", href: "https://example.com/?figures=1" }
const appLink = { type: "open_link", href: "/schedules" }

describe("WidgetFrame port", () => {
  it("hands one port over, only to its own frame's first page", async () => {
    const { host } = await mount()
    const { announce, frame, frameWindow, post } = currentFrame(host)
    expect(frame.getAttribute("sandbox")).toBe("allow-scripts")
    announce(window)
    expect(post).not.toHaveBeenCalled()
    announce(frameWindow)
    announce(frameWindow)
    expect(post).toHaveBeenCalledTimes(1)
  })

  it("gives a new URL a new frame, so the old page can't take its port", async () => {
    const { host } = await mount()
    const old = currentFrame(host)
    await act(async () => {
      setUrl("https://usercontent.example.com/two")
      await new Promise((resolve) => setTimeout(resolve, 10))
    })
    const next = currentFrame(host)
    expect(next.frame).not.toBe(old.frame)
    old.announce(old.frameWindow)
    expect(next.post).not.toHaveBeenCalled()
  })

  it("tells the widget when the theme or its size changes", async () => {
    const { host, render } = await mount()
    const { received, send } = currentFrame(host).connect()
    await send()
    document.documentElement.classList.add("dark")
    await send()
    await render("wide")
    await send()
    expect(received.map(({ type, theme, size }) => [type, theme, size])).toEqual([
      ["init", "light", "small"],
      ["context", "dark", "small"],
      ["context", "dark", "wide"],
    ])
  })
})

describe("WidgetFrame links", () => {
  it("opens a link only for a click inside the frame, once for each click", async () => {
    const { host, router } = await mount()
    const push = vi.spyOn(router.history, "push").mockImplementation(() => undefined)
    const { connect, frame } = currentFrame(host)
    const { send } = connect()

    // A click somewhere else in the app.
    activation.isActive = true
    await send(appLink)
    // The frame has the focus, but nobody clicked.
    activation.isActive = false
    frame.focus()
    await send(appLink)
    expect(push).not.toHaveBeenCalled()

    activation.isActive = true
    await send(appLink)
    await send(appLink)
    expect(push).toHaveBeenCalledTimes(1)
    now += 5_000
    await send(appLink)
    expect(push).toHaveBeenCalledTimes(2)
  })

  it("asks before leaving the app, and the answer's own click opens nothing more", async () => {
    const { host } = await mount()
    const open = vi.spyOn(window, "open").mockImplementation(() => null)
    const { connect, frame } = currentFrame(host)
    const { send } = connect()
    activation.isActive = true
    frame.focus()
    await send(externalLink)
    expect(document.body.textContent).toContain(externalLink.href)
    expect(open).not.toHaveBeenCalled()

    now += 60_000
    const confirm = [...document.querySelectorAll("button")].find(
      (button) => button.textContent === "Open Link"
    )
    await act(async () => {
      confirm?.click()
      await Promise.resolve()
    })
    expect(open).toHaveBeenCalledExactlyOnceWith(externalLink.href, "_blank", "noopener,noreferrer")
    frame.focus()
    await send(externalLink)
    expect(document.querySelector('[role="dialog"][data-open]')).toBeNull()
  })
})

describe("WidgetFrame data", () => {
  async function ask(...messages: unknown[]) {
    const { host } = await mount()
    const { received, send } = currentFrame(host).connect()
    for (const message of messages) await send(message)
    return received.filter(({ type }) => type === "data.result")
  }

  it("reads a declared slot once for a burst of requests, and nothing else", async () => {
    const saved = { data: { open: 4 }, saved_at: "2026-03-02T09:00:00Z" }
    readData.mockResolvedValue(saved)
    const answers = await ask(
      { type: "data.get", id: "1", key: "orders" },
      { type: "data.get", id: "2", key: "orders" },
      { type: "data.get", id: "3", key: "salaries" }
    )
    expect(answers).toEqual([
      { type: "data.result", id: "1", status: "ok", ...saved },
      { type: "data.result", id: "2", status: "ok", ...saved },
      { type: "data.result", id: "3", status: "error" },
    ])
    expect(readData.mock.calls).toEqual([["orders"]])
  })

  it("answers a failed read and a request it can't understand, so neither waits", async () => {
    readData.mockRejectedValue(new Error("offline"))
    const answers = await ask(
      { type: "data.get", id: "1", key: "orders" },
      { type: "data.get", id: "2", key: 7 }
    )
    expect(answers.map(({ id, status }) => [id, status])).toEqual([
      ["1", "error"],
      ["2", "error"],
    ])
  })
})

describe("WidgetFrame prompts", () => {
  it("opens a conversation with a declared prompt, once for each click", async () => {
    const { host, router } = await mount()
    const navigate = vi.spyOn(router, "navigate").mockResolvedValue()
    const { connect, frame } = currentFrame(host)
    const { send } = connect()
    frame.focus()
    await send({ type: "prompt.open", key: "review" })
    activation.isActive = true
    await send({ type: "prompt.open", key: "undeclared" })
    expect(navigate).not.toHaveBeenCalled()

    await send({ type: "prompt.open", key: "review" })
    await send({ type: "prompt.open", key: "review" })
    expect(navigate).toHaveBeenCalledExactlyOnceWith({
      search: { prompt: "Review the open orders", agent: "agent-1" },
      to: "/conversations/new",
    })
  })
})
