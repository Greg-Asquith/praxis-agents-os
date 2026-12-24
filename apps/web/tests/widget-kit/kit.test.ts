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
function loadKit() {
  const frame = document.createElement("iframe")
  document.body.append(frame)
  const child = frame.contentWindow as (Window & { eval: (code: string) => void; app: Kit }) | null
  if (!child) throw new Error("The test frame has no window")
  child.document.body.dataset["size"] = "small"
  // Its own console keeps the output clean.
  Object.assign(child, { console: { error: () => undefined } })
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

const SKILL = readFileSync(
  path.resolve(API_ARTIFACTS, "../agents/runtime/internal_skills/home-widgets.md"),
  "utf8"
)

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

  it("sends a link clicked before the port arrives", () => {
    const { app, body, connect } = loadKit()
    const link = app.el("a", { href: "/schedules" }, "Open")
    body.append(link)
    link.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }))
    expect(connect().postMessage).toHaveBeenCalledWith({ type: "open_link", href: "/schedules" })
  })
})

describe("widget kit formats", () => {
  it("formats amounts, and never guesses a currency or a value", () => {
    const { app } = loadKit()
    expect(app.format.money(-1234.5, "GBP")).toBe("-£1,234.50")
    expect(app.format.money(1234.5)).toBe("1,234.5")
    expect(app.format.compact("12480")).toBe("12.5K")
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

// Agents write widgets from this guide, so a name it has wrong breaks every one they build.
describe("the widget guide", () => {
  it("names only classes and helpers the kit has", () => {
    const { app } = loadKit()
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
    const examples = [...SKILL.matchAll(/```html\n([\s\S]*?)<script>([\s\S]*?)<\/script>/g)]
    expect(examples.length).toBeGreaterThan(0)
    for (const [, markup = "", script = ""] of examples) {
      const { body, connect, parse, run } = loadKit()
      body.innerHTML = markup
      run(script)
      parse()
      connect().onmessage?.({ data: { ...CONTEXT, locale: "en-GB", timeZone: "Europe/London" } })
      expect(body.querySelector(".pw-error")).toBeNull()
      const empty = [...body.querySelectorAll("[id]")].filter((node) => !node.textContent)
      expect(empty.map((node) => node.id)).toEqual([])
    }
  })
})
