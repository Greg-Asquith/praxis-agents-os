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

import {
  WidgetFrame,
  type RunFrameAction,
  type RunFrameModelCall,
} from "@/components/html/widget-frame"
import type {
  ArtifactAction,
  LiveKind,
  WidgetData,
  WidgetDataRequest,
  WidgetReadStatus,
  WidgetRefresh,
  WidgetSize,
  WidgetSource,
} from "@/lib/widgets"

const viewUrlQuery = queryOptions({
  queryKey: ["widget-view-url"] as readonly unknown[],
  queryFn: () => Promise.resolve({ url: "", expires_at: "" }),
  staleTime: Infinity,
})
const activation = { isActive: false }
const readData = vi.fn<(request: WidgetDataRequest) => Promise<WidgetData>>()
const onRead = vi.fn<(status: WidgetReadStatus) => void>()
const SLOTS = [{ key: "orders", description: "Open orders" }]
const PROMPTS = [{ key: "review", text: "Review the open orders", agent_id: "agent-1" }]
const SOURCES: WidgetSource[] = [
  {
    key: "visits",
    label: "Visits Report",
    provider_key: "test_provider",
    account_label: "Example site",
    details: [],
    refresh_minutes: 60,
    switch_label: "Period",
    options: [
      { value: "week", label: "Week" },
      { value: "month", label: "Month" },
    ],
  },
  {
    key: "find",
    label: "Search Notes",
    provider_key: null,
    account_label: null,
    details: [],
    refresh_minutes: 60,
    switch_label: null,
    options: [],
    inputs: [{ name: "query", label: "Search", type: "text", options: [], example: "renewal" }],
  },
]
const ACTIONS: ArtifactAction[] = [
  {
    key: "pause",
    label: "Pause Campaign",
    tool_label: "Pause Campaigns",
    provider_key: null,
    provider_label: null,
    account_id: null,
    account_label: null,
    details: [],
    inputs: [],
  },
]
const NO_DATA = { data: null, saved_at: null, problem: null, option: null, refresh_minutes: null }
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
  onRead.mockReset()
})

afterEach(() => {
  act(() => {
    root.unmount()
  })
  document.body.innerHTML = ""
  document.documentElement.className = ""
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

function setUrl(url: string) {
  client.setQueryData(viewUrlQuery.queryKey, { url, expires_at: "" })
}

async function mount({
  kind,
  onAction,
  onModelCall,
}: { kind?: LiveKind; onAction?: RunFrameAction; onModelCall?: RunFrameModelCall } = {}) {
  setUrl("https://usercontent.example.com/one")
  const router = createRouter({
    history: createMemoryHistory({ initialEntries: ["/"] }),
    routeTree: createRootRoute(),
  })
  const host = document.createElement("div")
  document.body.append(host)
  root = createRoot(host)
  const render = async (size: WidgetSize, refresh?: WidgetRefresh) => {
    await act(async () => {
      root.render(
        createElement(RouterContextProvider, {
          router,
          children: createElement(QueryClientProvider, {
            client,
            children: createElement(WidgetFrame, {
              ...(kind ? { kind } : {}),
              onAction,
              onModelCall,
              onRead,
              readData,
              refresh,
              settings: {
                size,
                slots: SLOTS,
                sources: SOURCES,
                prompts: PROMPTS,
                actions: ACTIONS,
                model_calls: [{ key: "summarise", label: "Summarise", instructions: "Sum up." }],
              },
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
    readData.mockResolvedValue({ ...NO_DATA, ...saved })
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
    expect(readData.mock.calls).toEqual([[{ key: "orders" }]])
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

describe("WidgetFrame sources", () => {
  const week = {
    ...NO_DATA,
    data: { visits: 10 },
    saved_at: "2026-03-02T09:00:00Z",
    option: "week",
  }

  async function connect() {
    const { host, render } = await mount()
    const { connect: open, frame } = currentFrame(host)
    const { received, send } = open()
    const results = () => received.filter(({ type }) => type === "data.result")
    return { frame, render, results, send }
  }

  it("gives account data only to a browser that enforces Trusted Types", async () => {
    readData.mockResolvedValue(week)
    const { results, send } = await connect()
    await send({ type: "data.get", id: "1", key: "visits" })
    expect(results()[0]).toMatchObject({ status: "error" })
    expect(results()[0]).not.toHaveProperty("data")
    expect(readData).not.toHaveBeenCalled()
  })

  it("reads again on a refresh, for the choice on show and not one that failed", async () => {
    vi.stubGlobal("trustedTypes", {})
    readData.mockResolvedValueOnce(week)
    const { render, results, send } = await connect()
    // Only the person's own Refresh reads the account early, whatever the widget sends.
    await send({ type: "data.get", id: "1", key: "visits", refresh: true })
    readData.mockResolvedValueOnce({ ...NO_DATA, problem: "rate_limited" })
    await send({ type: "data.get", id: "1", key: "visits", option: "month" })
    await send({ type: "data.get", id: "1", key: "visits", option: "salaries" })
    readData.mockResolvedValueOnce({ ...week, problem: "rate_limited" })
    await render("small", { count: 1, force: true })
    await send()

    expect(readData.mock.calls.map(([{ option, refresh }]) => [option, refresh])).toEqual([
      [undefined, undefined],
      ["month", undefined],
      [undefined, true],
    ])
    expect(results().map(({ status, data }) => [status, data])).toEqual([
      ["ok", week.data],
      ["error", undefined],
      ["error", undefined],
      // An older answer still draws. The app shows that it is out of date.
      ["ok", week.data],
    ])
    // Only a choice that loaded is remembered.
    expect(onRead.mock.calls.map(([{ chosen, problem }]) => [chosen, problem])).toEqual([
      [null, null],
      [null, "rate_limited"],
      [null, "rate_limited"],
    ])
  })

  it("looks up only for the person's own action in the frame, and never on a refresh", async () => {
    vi.stubGlobal("trustedTypes", {})
    readData.mockResolvedValue({ ...week, option: null })
    const { frame, render, results, send } = await connect()
    const lookup = { type: "data.get", id: "9", key: "find", values: { query: "pricing" } }
    // Nobody acted in the frame.
    await send(lookup)
    activation.isActive = true
    frame.focus()
    // Values for a source that takes none, a value that isn't declared, and none at all.
    await send({ ...lookup, key: "visits" })
    await send({ ...lookup, values: { query: "pricing", account: "other" } })
    await send({ type: "data.get", id: "9", key: "find" })
    expect(readData).not.toHaveBeenCalled()

    await send(lookup)
    await send(lookup)
    await render("small", { count: 1, force: true })
    await send()

    // Each one reads, with no answer kept between them.
    expect(readData.mock.calls).toEqual([
      [{ key: "find", values: { query: "pricing" } }],
      [{ key: "find", values: { query: "pricing" } }],
    ])
    expect(results().map(({ status }) => status)).toEqual([
      "error",
      "error",
      "error",
      "error",
      "ok",
      "ok",
    ])
    expect(onRead).not.toHaveBeenCalled()
  })

  it("remembers a choice the person comes back to before its answer is read again", async () => {
    vi.stubGlobal("trustedTypes", {})
    readData.mockImplementation(({ option }) =>
      Promise.resolve({ ...week, option: option ?? "week" })
    )
    const { send } = await connect()
    for (const option of ["week", "month", "week"]) {
      await send({ type: "data.get", id: "1", key: "visits", option })
    }
    expect(readData).toHaveBeenCalledTimes(2)
    expect(onRead.mock.calls.at(-1)?.[0].chosen).toBe("week")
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

describe("WidgetFrame actions", () => {
  const ask = { type: "action.run", id: "a1", key: "pause", values: {} }

  async function connect(kind: LiveKind) {
    const onAction = vi.fn<RunFrameAction>().mockResolvedValue("done")
    const { host } = await mount({ kind, onAction })
    const { connect: open, frame } = currentFrame(host)
    const { received, send } = open()
    const answers = () => received.filter(({ type }) => type === "action.result")
    return { answers, frame, onAction, send }
  }

  it("asks for a change only after the person's click in the frame, once for each", async () => {
    vi.stubGlobal("trustedTypes", {})
    readData.mockResolvedValue({ ...NO_DATA, data: { visits: 10 }, option: "week" })
    const { answers, frame, onAction, send } = await connect("artifact")
    await send({ type: "data.get", id: "1", key: "visits" })

    await send(ask)
    expect(answers()).toEqual([{ type: "action.result", id: "a1", status: "unavailable" }])
    expect(onAction).not.toHaveBeenCalled()

    activation.isActive = true
    frame.focus()
    await send({ ...ask, id: "a2" })
    await send({ ...ask, id: "a3" })
    expect(answers().map(({ status }) => status)).toEqual(["unavailable", "done", "unavailable"])
    expect(onAction).toHaveBeenCalledTimes(1)
    // A change that went through reads the source again.
    expect(readData).toHaveBeenCalledTimes(2)
  })

  it("refuses a change from a Home widget", async () => {
    const { answers, frame, onAction, send } = await connect("widget")
    activation.isActive = true
    frame.focus()
    await send(ask)
    expect(answers().map(({ status }) => status)).toEqual(["unavailable"])
    expect(onAction).not.toHaveBeenCalled()
  })
})

describe("WidgetFrame model calls", () => {
  const ask = { type: "model.run", id: "m1", key: "summarise", text: "Mon 10, Tue 11" }

  async function connect(kind: LiveKind) {
    const onModelCall = vi
      .fn<RunFrameModelCall>()
      .mockResolvedValue({ status: "done", text: "Visits rose." })
    const { host } = await mount({ kind, onModelCall })
    const { connect: open, frame } = currentFrame(host)
    const { received, send } = open()
    const answers = () => received.filter(({ type }) => type === "model.result")
    return { answers, frame, onModelCall, send }
  }

  it("asks a model only after the person's click in the frame, once for each", async () => {
    const { answers, frame, onModelCall, send } = await connect("artifact")

    await send(ask)
    expect(answers()).toEqual([{ type: "model.result", id: "m1", status: "unavailable" }])

    activation.isActive = true
    frame.focus()
    await send({ ...ask, id: "m2" })
    await send({ ...ask, id: "m3" })
    // A key the version doesn't declare, and text over the limit, never reach the app's route.
    await send({ ...ask, id: "m4", key: "other" })
    await send({ ...ask, id: "m5", text: "x".repeat(20_001) })
    expect(answers().slice(1)).toEqual([
      { type: "model.result", id: "m2", status: "done", text: "Visits rose." },
      { type: "model.result", id: "m3", status: "unavailable" },
      { type: "model.result", id: "m4", status: "unavailable" },
      { type: "model.result", id: "m5", status: "failed" },
    ])
    expect(onModelCall).toHaveBeenCalledExactlyOnceWith({ key: "summarise", text: ask.text })
  })

  it("refuses a model call from a Home widget", async () => {
    const { answers, frame, onModelCall, send } = await connect("widget")
    activation.isActive = true
    frame.focus()
    await send(ask)
    expect(answers().map(({ status }) => status)).toEqual(["unavailable"])
    expect(onModelCall).not.toHaveBeenCalled()
  })
})
