// apps/web/tests/widget-kit/kit.test.ts
// @vitest-environment jsdom

import { readFileSync, readdirSync } from "node:fs"
import path from "node:path"
import { afterEach, describe, expect, it, vi } from "vitest"

import { TOKEN_NAMES } from "@/lib/widget-bridge"
import { WIDGET_LINK_SECTIONS } from "@/lib/widget-links"

type Kit = {
  size: string
  theme: string
  locale: string
  timeZone: string
  ready: (callback: () => void) => void
  switch: (target: unknown, keys: string | string[]) => Element
  onData: (key: string, render: (data: unknown, about: unknown) => void, target?: unknown) => void
  form: (
    target: unknown,
    key: string,
    render: (data: unknown, about: unknown) => void,
    results?: unknown
  ) => Element
  lookup: (
    key: string,
    values: object,
    render: (data: unknown, about: unknown) => void,
    target?: unknown
  ) => void
  action: (key: string, values?: object) => Promise<string>
  actionForm: (target: unknown, key: string, done?: (status: string) => void) => Element
  model: (key: string, text: unknown) => Promise<{ status: string; text: string }>
  onContext: (callback: () => void) => void
  text: (target: unknown, value: unknown) => Element
  list: (target: unknown, items: unknown[]) => Element
  el: (tag: string, attributes: object, children?: unknown) => Element
  daysUntil: (value: string, now?: string) => number | null
  format: {
    compact: (value: unknown) => string
    money: (value: unknown, currency?: string) => string
    date: (value: unknown, style?: string) => string
  }
  chart: Record<"sparkline" | "bars" | "donut", (target: unknown, items: unknown[]) => Element>
}

const API_ARTIFACTS = path.resolve(import.meta.dirname, "../../../api/services/artifacts")
const SCRIPTS = `${API_ARTIFACTS}/widget_kit/scripts/`
// Joined as render_widget_document.py joins them.
const KIT = `(() => {"use strict"\n${readdirSync(SCRIPTS)
  .sort()
  .map((name) => readFileSync(SCRIPTS + name, "utf8"))
  .join("\n")}\n})()`

afterEach(() => {
  document.body.innerHTML = ""
})

// Runs the kit in a real child window, so its parent is the app's window.
function loadKit({ artifact = false } = {}) {
  const frame = document.createElement("iframe")
  document.body.append(frame)
  const child = frame.contentWindow as (Window & { eval: (code: string) => void; app: Kit }) | null
  if (!child) throw new Error("The test frame has no window")
  if (artifact) {
    // What the server's script tag tells the kit.
    Object.defineProperty(child.document, "currentScript", {
      value: { dataset: { kind: "artifact" } },
    })
  }
  child.document.body.dataset["size"] = "small"
  // Its own console keeps the output clean.
  // jsdom has no peer connection, so the test gives it one to remove.
  Object.assign(child, { console: { error: () => undefined }, RTCPeerConnection: vi.fn() })
  child.eval(KIT)
  child.app.locale = "en-GB"
  child.app.timeZone = "Europe/London"
  return {
    app: child.app,
    body: child.document.body,
    run: (script: string) => {
      child.eval(script)
    },
    document: child.document,
    parse: () => child.document.dispatchEvent(new Event("DOMContentLoaded")),
    // What the app does when it answers: a port in a window message, then a message on it.
    connect: (source: Window = child.parent) => {
      const port = { onmessage: null as ((event: unknown) => void) | null, postMessage: vi.fn() }
      const event = new Event("message")
      Object.assign(event, { source, data: { type: "app-frame-init" }, ports: [port] })
      child.dispatchEvent(event)
      return port
    },
  }
}

const CONTEXT = { type: "init", theme: "dark", size: "large", tokens: { "--link": "red" } }

const readGuide = (name: string) =>
  readFileSync(path.resolve(API_ARTIFACTS, `../agents/runtime/internal_skills/${name}.md`), "utf8")

describe("widget kit start", () => {
  it("draws once with the app's context, and takes a port only from the app", () => {
    const { app, connect, document: page, parse } = loadKit()
    const draw = vi.fn()
    app.ready(() => {
      draw(app.theme, app.size)
    })
    parse()
    expect(draw).not.toHaveBeenCalled()
    const stranger = document.createElement("iframe")
    document.body.append(stranger)
    if (!stranger.contentWindow) throw new Error("The test frame has no window")
    expect(connect(stranger.contentWindow).onmessage).toBeNull()

    connect().onmessage?.({ data: CONTEXT })
    expect(draw.mock.calls).toEqual([["dark", "large"]])
    expect(page.documentElement.style.getPropertyValue("--link")).toBe("red")
  })

  it("replaces a widget that fails to draw, but keeps one that fails later", () => {
    const broken = () => {
      throw new Error("broken")
    }
    const first = loadKit()
    first.app.ready(broken)
    first.parse()
    first.connect().onmessage?.({ data: CONTEXT })
    expect(first.body.querySelector(".pw-error")).not.toBeNull()

    const later = loadKit()
    later.app.onContext(broken)
    later.parse()
    const port = later.connect()
    port.onmessage?.({ data: CONTEXT })
    port.onmessage?.({ data: { ...CONTEXT, type: "context" } })
    expect(later.body.querySelector(".pw-error")).toBeNull()
  })

  it("sends a prompt button's key, not the link it is made from", () => {
    const { app, body, connect } = loadKit()
    const button = app.el("a", { href: "/schedules", "data-ask": "review" }, "Review")
    body.append(button)
    button.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }))
    expect(connect().postMessage.mock.calls).toEqual([[{ type: "prompt.open", key: "review" }]])
  })

  it("sends a link clicked before the port arrives", () => {
    const { app, body, connect } = loadKit()
    const link = app.el("a", { href: "/schedules" }, "Open")
    body.append(link)
    link.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }))
    expect(connect().postMessage).toHaveBeenCalledWith({ type: "open_link", href: "/schedules" })
  })
})

describe("widget kit sandbox", () => {
  it.each([
    ["a frame", `document.createElement("IFRAME")`],
    ["a namespaced link", `document.createElementNS("http://www.w3.org/1999/xhtml", "x:link")`],
    [
      "a new document whose root is a link",
      `document.implementation.createDocument("http://www.w3.org/1999/xhtml", "link")`,
    ],
    [
      "a name that changes when it is read again",
      `document.createElement({ reads: 0, toString() { return this.reads++ ? "p" : "link" } })`,
    ],
  ])("refuses %s", (_name, script) => {
    const { run } = loadKit()
    expect(() => {
      run(script)
    }).toThrow()
  })

  it("leaves no peer connection or element class to build one from", () => {
    const { run } = loadKit()
    run(`if ([typeof RTCPeerConnection, typeof customElements, typeof HTMLIFrameElement,
      typeof HTMLLinkElement].some((type) => type !== "undefined")) throw new Error("left open")`)
  })
})

describe("widget kit data", () => {
  function ask(render: (data: unknown, about: unknown) => void) {
    const { app, body, connect, parse } = loadKit()
    // Nested, because a widget puts everything inside app.ready.
    app.ready(() => {
      app.onData("orders", render)
    })
    parse()
    const port = connect()
    port.onmessage?.({ data: CONTEXT })
    const answer = (result: object) =>
      port.onmessage?.({ data: { type: "data.result", id: "1", ...result } })
    return { answer, cover: () => body.querySelector(".pw-state")?.classList[1], port }
  }

  it("covers the widget until its data is drawn", () => {
    const render = vi.fn()
    const { answer, cover, port } = ask(render)
    expect(port.postMessage).toHaveBeenCalledWith({ type: "data.get", id: "1", key: "orders" })
    expect(cover()).toBe("loading")
    answer({ status: "ok", data: { open: 4 }, saved_at: "2026-03-02T09:00:00Z" })
    expect(render.mock.calls).toEqual([[{ open: 4 }, { savedAt: "2026-03-02T09:00:00Z" }]])
    expect(cover()).toBeUndefined()
  })

  it("says so when there is no data, when it fails, and when it can't be drawn", () => {
    const render = vi.fn(() => {
      throw new Error("broken")
    })
    const empty = ask(render)
    empty.answer({ status: "ok", data: null, saved_at: null })
    expect(empty.cover()).toBe("empty")
    expect(render).not.toHaveBeenCalled()
    const failed = ask(render)
    failed.answer({ status: "error" })
    expect(failed.cover()).toBe("failed")
    const broken = ask(render)
    broken.answer({ status: "ok", data: {}, saved_at: null })
    expect(broken.cover()).toBe("failed")
  })
})

describe("widget kit in an Artifact", () => {
  it("marks the section a key draws, and leaves the rest of the page alone", () => {
    const { app, body, connect, parse } = loadKit({ artifact: true })
    body.innerHTML = '<h1>Report</h1><section id="orders"></section>'
    app.ready(() => {
      throw new Error("broken")
    })
    app.onData("orders", (data) => app.text("#orders", (data as { open: number }).open), "#orders")
    parse()
    const section = body.querySelector("#orders")
    expect(section?.querySelector(".pw-section-state")?.classList[1]).toBe("loading")
    const port = connect()
    port.onmessage?.({ data: { type: "init", theme: "dark", tokens: {} } })
    port.onmessage?.({ data: { type: "data.result", id: "1", status: "error", message: "No" } })
    expect(section?.querySelector(".pw-section-state")?.textContent).toBe("No")
    port.onmessage?.({ data: { type: "data.result", id: "1", status: "ok", data: { open: 4 } } })
    expect(section?.textContent).toBe("4")
    expect(section?.classList.contains("pw-covered")).toBe(false)
    expect(body.querySelector("h1, .pw-error")?.textContent).toBe("Report")
  })

  it("shows a failure in a section that another key has drawn", () => {
    const { app, body, connect, parse } = loadKit({ artifact: true })
    body.innerHTML = '<section id="orders"></section>'
    app.onData("orders", vi.fn(), "#orders")
    app.onData("returns", vi.fn(), "#orders")
    parse()
    const port = connect()
    port.onmessage?.({ data: { type: "init", theme: "dark", tokens: {} } })
    port.onmessage?.({ data: { type: "data.result", id: "1", status: "error", message: "No" } })
    port.onmessage?.({ data: { type: "data.result", id: "2", status: "ok", data: { open: 4 } } })
    expect(body.querySelector("#orders .pw-section-state")?.textContent).toBe("No")
  })
})

describe("widget kit lookups", () => {
  const inputs = {
    find: [
      { name: "query", label: "Search", type: "text", options: [], example: "renewal" },
      { name: "limit", label: "How Many", type: "whole_number", options: [], example: 5 },
      { name: "open", label: "Open Only", type: "yes_no", options: [], example: true },
    ],
  }

  it("sends each field as its own type, and draws only the last answer", () => {
    const { app, body, connect, parse } = loadKit({ artifact: true })
    body.innerHTML = '<div id="form"></div><section id="found"></section>'
    const render = vi.fn()
    app.form("#form", "find", render, "#found")
    parse()
    const port = connect()
    port.onmessage?.({ data: { type: "init", theme: "light", tokens: {}, inputs } })
    const [query, limit, open] = [...body.querySelectorAll<HTMLInputElement>("#form input")]
    const button = body.querySelector<HTMLButtonElement>("#form button")
    if (!query || !limit || !open || !button) throw new Error("The form did not draw")

    // A field left empty, or a number that isn't whole, is never sent.
    query.value = "pricing"
    limit.value = "2.5"
    button.click()
    expect(port.postMessage).not.toHaveBeenCalled()
    limit.value = "3"
    button.click()
    const values = { query: "pricing", limit: 3, open: false }
    expect(port.postMessage).toHaveBeenLastCalledWith({
      type: "data.get",
      id: "lookup-1",
      key: "find",
      values,
    })
    expect(body.querySelector("#found .pw-section-state")?.classList[1]).toBe("loading")
    // One at a time: the button waits for the answer.
    button.click()
    expect(port.postMessage).toHaveBeenCalledTimes(1)

    port.onmessage?.({ data: { type: "data.result", id: "lookup-1", status: "error" } })
    button.click()
    const answer = { status: "ok", data: { notes: 2 }, saved_at: null }
    port.onmessage?.({ data: { type: "data.result", id: "lookup-1", ...answer, data: "old" } })
    expect(render).not.toHaveBeenCalled()
    port.onmessage?.({ data: { type: "data.result", id: "lookup-2", ...answer } })
    expect(render.mock.calls).toEqual([[{ notes: 2 }, { savedAt: null, values }]])
    expect(body.querySelector("#found")?.classList.contains("pw-covered")).toBe(false)
  })

  it("frees the form's button when another lookup of the key replaces its own", () => {
    const { app, body, connect, parse } = loadKit({ artifact: true })
    body.innerHTML = '<div id="form"></div><section id="found"></section>'
    app.form("#form", "one", vi.fn(), "#found")
    parse()
    const port = connect()
    const one = [{ name: "query", label: "Search", type: "text", options: [], example: "a" }]
    port.onmessage?.({ data: { type: "init", theme: "light", tokens: {}, inputs: { one } } })
    const query = body.querySelector<HTMLInputElement>("#form input")
    const button = body.querySelector<HTMLButtonElement>("#form button")
    if (!query || !button) throw new Error("The form did not draw")
    query.value = "pricing"
    button.click()
    expect(button.disabled).toBe(true)

    app.lookup("one", { query: "renewal" }, vi.fn(), "#found")
    expect(button.disabled).toBe(false)
  })
})

describe("widget kit model calls", () => {
  it("resolves with the answer, or with a line to show when there is none", async () => {
    const { app, connect, parse } = loadKit({ artifact: true })
    parse()
    const port = connect()
    const first = app.model("summarise", "Mon 10")
    const second = app.model("summarise", "Tue 11")
    port.onmessage?.({ data: { type: "model.result", id: "model-2", status: "limited" } })
    port.onmessage?.({
      data: { type: "model.result", id: "model-1", status: "done", text: "Visits rose." },
    })
    const [answer, refused] = await Promise.all([first, second])
    expect(answer).toEqual({ status: "done", text: "Visits rose." })
    expect(refused.status).toBe("limited")
    expect(refused.text).not.toBe("")
    // Text the app would refuse is never sent.
    await expect(app.model("summarise", "x".repeat(20_001))).resolves.toMatchObject({
      status: "failed",
    })
    expect(port.postMessage).toHaveBeenCalledTimes(2)
    expect(port.postMessage).toHaveBeenCalledWith({
      type: "model.run",
      id: "model-1",
      key: "summarise",
      text: "Mon 10",
    })
  })
})

describe("widget kit actions", () => {
  it("resolves with the app's own word, and with unknown for one it doesn't know", async () => {
    const { app, connect, parse } = loadKit({ artifact: true })
    parse()
    const port = connect()
    const first = app.action("pause", { name: "Spring" })
    const second = app.action("pause")
    port.onmessage?.({ data: { type: "action.result", id: "action-2", status: "finished" } })
    port.onmessage?.({ data: { type: "action.result", id: "action-1", status: "limited" } })
    await expect(Promise.all([first, second])).resolves.toEqual(["limited", "unknown"])
    expect(port.postMessage).toHaveBeenCalledWith({
      type: "action.run",
      id: "action-1",
      key: "pause",
      values: { name: "Spring" },
    })
  })

  it("asks for a change with each field in its own type", async () => {
    const { app, body, connect, parse } = loadKit({ artifact: true })
    body.innerHTML = '<div id="form"></div>'
    const done = vi.fn()
    app.actionForm("#form", "budget", done)
    parse()
    const port = connect()
    const actions = {
      budget: [{ name: "amount", label: "Amount", type: "number", options: [], example: 10 }],
    }
    port.onmessage?.({ data: { type: "init", theme: "light", tokens: {}, inputs: {}, actions } })
    const amount = body.querySelector<HTMLInputElement>("#form input")
    const button = body.querySelector<HTMLButtonElement>("#form button")
    if (!amount || !button) throw new Error("The form did not draw")
    amount.value = "12.5"
    button.click()
    expect(port.postMessage).toHaveBeenLastCalledWith({
      type: "action.run",
      id: "action-1",
      key: "budget",
      values: { amount: 12.5 },
    })
    port.onmessage?.({ data: { type: "action.result", id: "action-1", status: "done" } })
    await vi.waitFor(() => {
      expect(done).toHaveBeenCalledWith("done", { amount: 12.5 })
    })
  })
})

describe("widget kit sources", () => {
  const options = [
    { value: "week", label: "Week" },
    { value: "month", label: "Month" },
  ]
  function visits() {
    const { app, body, connect, parse } = loadKit()
    body.innerHTML = '<div id="period"></div>'
    const drawn: unknown[] = []
    app.onData("visits", (data) => {
      drawn.push(data)
      app.switch("#period", "visits")
    })
    parse()
    const port = connect()
    port.onmessage?.({ data: CONTEXT })
    const answer = (value: string, data: unknown, extra: object = {}) =>
      port.onmessage?.({
        data: {
          type: "data.result",
          id: "1",
          status: "ok",
          data,
          saved_at: "2026-03-02T09:00:00Z",
          choice: { label: "Period", options, value },
          ...extra,
        },
      })
    const fail = (extra: object) =>
      port.onmessage?.({ data: { type: "data.result", id: "1", status: "error", ...extra } })
    const buttons = () => [...body.querySelectorAll<HTMLButtonElement>("#period button")]
    return {
      answer,
      buttons,
      cover: () => body.querySelector(".pw-state")?.textContent,
      drawn,
      fail,
      port,
      pressed: () =>
        buttons().find((button) => button.getAttribute("aria-pressed") === "true")?.textContent,
    }
  }

  it("draws again on a refresh, and keeps what it shows when one fails", () => {
    const { answer, cover, drawn, fail } = visits()
    answer("week", 1)
    answer("week", 2)
    fail({ message: "The account is busy." })
    expect([drawn, cover()]).toEqual([[1, 2], undefined])
    // The person can't read it any more.
    fail({ message: "You have no access.", refused: true })
    expect(cover()).toBe("You have no access.")
  })

  it("switches to the choice clicked last, and back when it can't be read", () => {
    const { answer, buttons, drawn, fail, port, pressed } = visits()
    answer("week", "week")
    buttons()[1]?.click()
    expect(port.postMessage).toHaveBeenLastCalledWith({
      type: "data.get",
      id: "1",
      key: "visits",
      option: "month",
    })
    expect(pressed()).toBe("Month")
    // A refresh that began before the click must not take the choice back.
    answer("week", "late")
    answer("month", "month", { option: "month" })
    expect([drawn, pressed()]).toEqual([["week", "month"], "Month"])
    buttons()[0]?.click()
    fail({ option: "week", message: "The account is busy." })
    expect(pressed()).toBe("Month")
  })
})

describe("widget kit linked sources", () => {
  function linked() {
    const { app, body, connect, parse } = loadKit()
    body.innerHTML = '<div id="period"></div>'
    const drawn: string[] = []
    app.ready(() => {
      app.switch("#period", ["daily", "totals"])
      for (const key of ["daily", "totals"]) {
        app.onData(key, (data) => drawn.push(`${key} ${String(data)}`))
      }
    })
    parse()
    const port = connect()
    port.onmessage?.({ data: CONTEXT })
    const answer = (id: string, value: string, extra: object = {}) =>
      port.onmessage?.({
        data: {
          type: "data.result",
          id,
          status: "ok",
          data: value,
          saved_at: null,
          choice: {
            label: "Period",
            options: ["week", "month"].map((option) => ({ value: option, label: option })),
            value,
          },
          ...extra,
        },
      })
    const click = (value: string) => {
      const buttons = [...body.querySelectorAll<HTMLButtonElement>("#period button")]
      buttons.find((button) => button.textContent === value)?.click()
    }
    const asked = () => {
      const messages = port.postMessage.mock.calls.map(
        ([message]) => message as { key: string; option?: string }
      )
      port.postMessage.mockClear()
      return messages.map(({ key, option }) => `${key} ${option ?? ""}`.trim())
    }
    const pressed = () => body.querySelector('[aria-pressed="true"]')?.textContent
    return { answer, asked, click, drawn, pressed }
  }

  it("draws a new choice only when every source has it", () => {
    const { answer, asked, click, drawn, pressed } = linked()
    answer("1", "week")
    answer("2", "week")
    drawn.length = 0
    asked()
    click("month")
    expect(asked()).toEqual(["daily month", "totals month"])
    answer("1", "month", { option: "month" })
    expect(drawn).toEqual([])
    answer("2", "month", { option: "month" })
    expect([drawn, pressed()]).toEqual([["daily month", "totals month"], "month"])
  })

  it("keeps every source on the old choice when one can't be read", () => {
    const { answer, asked, click, drawn, pressed } = linked()
    answer("1", "week")
    answer("2", "week")
    drawn.length = 0
    click("month")
    asked()
    answer("1", "month", { option: "month" })
    answer("2", "month", { option: "month", status: "error" })
    expect([drawn, pressed()]).toEqual([[], "week"])
    // The app had taken the first source's new choice, so it is told to go back.
    expect(asked()).toEqual(["daily week"])
  })

  it("moves a source that starts on another choice to match the first", () => {
    const { answer, asked } = linked()
    asked()
    answer("1", "month")
    answer("2", "week")
    expect(asked()).toEqual(["daily month", "totals month"])
  })
})

describe("widget kit formats", () => {
  it("formats amounts, and never guesses a currency or a value", () => {
    const { app } = loadKit()
    expect(app.format.money(-1234.5, "GBP")).toBe("-£1,234.50")
    expect(app.format.money(1234.5)).toBe("1,234.5")
    // The suffix's case depends on the runtime's locale data.
    expect(app.format.compact("12480")).toMatch(/^12\.5k$/i)
    expect([null, "", "n/a", Number.NaN].map((value) => app.format.compact(value))).toEqual(
      Array(4).fill("–")
    )
  })

  it("keeps a calendar date on its day and counts days in the person's time zone", () => {
    const { app } = loadKit()
    app.timeZone = "America/Los_Angeles"
    expect(app.format.date("2026-03-14", "long")).toBe("14 March 2026")
    // 02:00 UTC on the 14th is still the 13th in Los Angeles.
    expect(app.daysUntil("2026-03-14", "2026-03-14T02:00:00Z")).toBe(1)
  })
})

describe("widget kit content", () => {
  it("writes markup as text and drops attributes that run or style", () => {
    const { app, body } = loadKit()
    const markup = "<img src=x onerror=alert(1)>"
    app.list(body, [markup])
    expect(body.querySelector("img")).toBeNull()
    expect(body.textContent).toBe(markup)
    const built = app.el("p", { ONCLICK: "x()", style: "color:red", srcdoc: "x", title: "ok" })
    expect(built.getAttributeNames()).toEqual(["title"])
  })
})

describe("widget kit charts", () => {
  function draw(kind: keyof Kit["chart"], items: unknown[]) {
    const { app, body } = loadKit()
    return app.chart[kind](body, items)
  }

  it("keeps a missing value's place in a trend", () => {
    const line = draw("sparkline", [0, null, null, 10]).lastElementChild
    expect(line?.getAttribute("d")).toBe("M0.00 30.00 L100.00 2.00")
  })

  it("hangs negative bars below zero", () => {
    const bars = draw("bars", [
      { label: "Up", value: 30 },
      { label: "Down", value: -10 },
    ])
    expect(bars.nextElementSibling?.textContent).toBe("UpDown")
    expect(
      [...bars.querySelectorAll("rect")].map((bar) => [
        bar.getAttribute("y"),
        bar.getAttribute("height"),
      ])
    ).toEqual([
      ["0.00", "30.00"],
      ["30.00", "10.00"],
    ])
  })

  it("folds a ring's sixth part and beyond into the fifth", () => {
    const values = [40, 20, 10, 10, 10, 10, 0, -5]
    const ring = draw(
      "donut",
      values.map((value, index) => ({ label: `P${String(index)}`, value }))
    )
    expect(ring.getAttribute("aria-label")).toBe("P0: 40, P1: 20, P2: 10, P3: 10, Other: 20")
    expect(ring.querySelectorAll("circle")).toHaveLength(5)
  })
})

it("allows the same app pages as the API's widget checks", () => {
  const source = readFileSync(`${API_ARTIFACTS}/widgets/validate_widget_content.py`, "utf8")
  const sections = /WIDGET_LINK_SECTIONS = \(([^)]*)\)/.exec(source)?.[1] ?? ""
  expect([...sections.matchAll(/"(\w+)"/g)].map((match) => match[1])).toEqual(WIDGET_LINK_SECTIONS)
})

// A rebrand changes index.css only, so the kit and the bridge must follow it exactly.
it("takes every colour from the app's stylesheet and keeps none of its own", () => {
  const appCss = readFileSync(path.resolve(import.meta.dirname, "../../src/index.css"), "utf8")
  const root = /^:root \{(.*?)^\}/ms.exec(appCss)?.[1] ?? ""
  expect(TOKEN_NAMES).toEqual([...root.matchAll(/^\s+(--[\w-]+):/gm)].map((match) => match[1]))

  const kitCss = ["kit.css", "widget.css"]
    .map((name) => readFileSync(`${API_ARTIFACTS}/widget_kit/${name}`, "utf8"))
    .join("")
  const used = [...(kitCss + KIT).matchAll(/var\((--[\w-]+)[,)]/g)].map((match) => match[1])
  expect(used.filter((name) => !["--font-sans", ...TOKEN_NAMES].includes(name ?? ""))).toEqual([])
  expect(kitCss).not.toMatch(/#[0-9a-f]{3,8}\b|\b(?:rgb|hsl|oklch)a?\(|^\s*--[\w-]+:/im)
})

// Agents write from these guides, so a name one has wrong breaks everything they build from it.
describe.each([
  { name: "home-widgets", artifact: false },
  { name: "artifacts", artifact: true },
])("the $name guide", ({ artifact, name }) => {
  const SKILL = readGuide(name)

  it("names only classes and helpers the kit has", () => {
    const { app } = loadKit({ artifact })
    const kitCss = ["kit.css", "widget.css"]
      .map((name) => readFileSync(`${API_ARTIFACTS}/widget_kit/${name}`, "utf8"))
      .join("")
    const classes = [...SKILL.matchAll(/\bpw-[a-z][a-z-]*[a-z]/g)].map(([name]) => name)
    expect(classes.filter((name) => !kitCss.includes(`.${name}`))).toEqual([])
    const helpers = [...SKILL.matchAll(/\bapp\.([a-z]\w*(?:\.\w+)?)/g)].map((match) => match[1])
    const has = (name = "") =>
      name.split(".").reduce<unknown>((at, key) => (at as Record<string, unknown>)[key], app) !==
      undefined
    expect(helpers.length).toBeGreaterThan(0)
    expect(helpers.filter((name) => !has(name))).toEqual([])
  })

  it("has examples that draw", () => {
    // An example that draws data has what it expects in the JSON block after it.
    const examples = [
      ...SKILL.matchAll(
        /```html\n([\s\S]*?)<script>([\s\S]*?)<\/script>\n(?:<\/body>\n<\/html>\n)?```(?:(?!```)[\s\S])*(?:```json\n([\s\S]*?)```)?/g
      ),
    ]
    expect(examples.length).toBeGreaterThan(0)
    for (const [, markup = "", script = "", json = "null"] of examples) {
      const { body, connect, parse, run } = loadKit({ artifact })
      body.innerHTML = markup
      run(script)
      parse()
      const port = connect()
      port.onmessage?.({ data: { ...CONTEXT, locale: "en-GB", timeZone: "Europe/London" } })
      const requests = script.match(/app\.onData\(/g) ?? []
      requests.forEach((_, index) => {
        port.onmessage?.({
          data: {
            type: "data.result",
            id: String(index + 1),
            status: "ok",
            data: JSON.parse(json) as unknown,
            choice: { label: null, options: [{ value: "week", label: "Week" }], value: "week" },
            saved_at: "2026-03-02T09:00:00Z",
          },
        })
      })
      expect(body.querySelector(".pw-error, .pw-state, .pw-section-state")).toBeNull()
      // A message for when there is no data stays blank, and the kit hides it.
      const empty = [...body.querySelectorAll("[id]:not(.pw-empty)")].filter(
        (node) => !node.textContent
      )
      expect(empty.map((node) => node.id)).toEqual([])
    }
  })
})
