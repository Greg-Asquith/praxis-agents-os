// apps/web/tests/components/html/widget-source-list.test.ts
// @vitest-environment jsdom

import { act, createElement } from "react"
import { createRoot, type Root } from "react-dom/client"
import { afterEach, beforeEach, expect, it, vi } from "vitest"

import { WidgetSourceList } from "@/components/html/widget-source-list"
import type { WidgetSource } from "@/lib/widgets"

let root: Root

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
  const host = document.createElement("div")
  document.body.append(host)
  root = createRoot(host)
})

afterEach(() => {
  act(() => {
    root.unmount()
  })
  document.body.innerHTML = ""
  vi.unstubAllGlobals()
})

function source(key: string, accountId: string, minutes: number, search: string): WidgetSource {
  return {
    key,
    label: "Search Mail",
    provider_key: "test_provider",
    provider_label: "Mail",
    account_id: accountId,
    account_label: "Support",
    details: [{ label: "Search", value: search }],
    refresh_minutes: minutes,
    switch_label: null,
    options: [],
  }
}

it("counts accounts that share a name apart, and shows every read once details open", () => {
  const sources = [
    source("all", "one", 1_440, "in:inbox"),
    source("unread", "one", 1_440, "is:unread"),
    source("other", "two", 15, "is:starred"),
  ]
  act(() => {
    root.render(createElement(WidgetSourceList, { sources }))
  })
  expect(document.querySelectorAll("section > ul > li")).toHaveLength(2)
  // The summary gives the fastest rate, so it never understates how often accounts are read.
  expect(document.querySelector("h3")?.textContent).toBe(
    "Reads 2 accounts as often as every 15 minutes"
  )

  act(() => {
    document.querySelector<HTMLElement>("button[aria-expanded]")?.click()
  })
  const text = document.querySelector("section > ul")?.textContent
  for (const { details } of sources) {
    expect(text).toContain(details[0]?.value)
  }
})
