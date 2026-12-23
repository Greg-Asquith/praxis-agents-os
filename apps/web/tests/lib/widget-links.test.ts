// apps/web/tests/lib/widget-links.test.ts

import { expect, it } from "vitest"

import { resolveWidgetLink } from "@/lib/widget-links"

it("opens a listed app page or an https address, and nothing else", () => {
  expect(resolveWidgetLink("/schedules/abc-1")).toEqual({ kind: "app", path: "/schedules/abc-1" })
  expect(resolveWidgetLink("https://example.com/?a=1")).toEqual({
    kind: "external",
    url: "https://example.com/?a=1",
  })
  for (const href of [
    "/settings/members",
    "/schedules/../settings",
    "/conversations/new?prompt=send",
    "//example.com",
    "javascript:alert(1)",
    "http://example.com",
    "https://bank.example@evil.example",
    `https://example.com/${"a".repeat(2048)}`,
  ]) {
    expect(resolveWidgetLink(href), href).toBeNull()
  }
})
