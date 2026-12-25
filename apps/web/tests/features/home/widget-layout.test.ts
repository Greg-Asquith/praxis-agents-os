// apps/web/tests/features/home/widget-layout.test.ts

import { describe, expect, it } from "vitest"

import type { HomeWidget } from "@/features/home/types"
import { nextReadAt } from "@/features/home/use-widget-refresh"
import {
  changeWidgetLayout,
  keepDocumentOrder,
  type WidgetLayoutChange,
} from "@/features/home/widget-layout"

const items = ["a", "b", "c"].map((id): HomeWidget => ({
  artifact_id: id,
  can_edit: true,
  conversation_id: null,
  current_version_id: `${id}-v1`,
  options: {},
  prompts: [],
  refresh_minutes: null,
  slots: [],
  sources: [],
  size: "small",
  title: id,
}))

function layout(next: HomeWidget[]) {
  return next.map((item) => `${item.artifact_id}:${item.size}`).join(" ")
}

describe("changeWidgetLayout", () => {
  it.each<[WidgetLayoutChange, string]>([
    [{ type: "place", artifactId: "a", index: 2 }, "b:small c:small a:small"],
    [{ type: "place", artifactId: "c", index: 0 }, "c:small a:small b:small"],
    [{ type: "resize", artifactId: "b", size: "large" }, "a:small b:large c:small"],
    [{ type: "remove", artifactId: "b" }, "a:small c:small"],
  ])("applies %o once, however often it is repeated", (change, expected) => {
    const changed = changeWidgetLayout(items, change)
    expect(layout(changed)).toBe(expected)
    expect(changeWidgetLayout(changed, change)).toBe(changed)
  })
})

describe("changeWidgetLayout for a widget's data", () => {
  it("keeps the rate and every choice through the other changes", () => {
    const changes: WidgetLayoutChange[] = [
      { type: "set_rate", artifactId: "a", minutes: 60 },
      { type: "choose", artifactId: "a", key: "visits", option: "month" },
      { type: "choose", artifactId: "a", key: "sales", option: "week" },
      { type: "resize", artifactId: "a", size: "wide" },
    ]
    const changed = changes.reduce(changeWidgetLayout, items)
    expect(changed[0]).toMatchObject({
      options: { visits: "month", sales: "week" },
      refresh_minutes: 60,
      size: "wide",
    })
    expect(changes.slice(2).reduce(changeWidgetLayout, changed)).toBe(changed)
  })
})

describe("nextReadAt", () => {
  const minute = 60_000
  const read = { key: "visits", chosen: null, problem: null, receivedAt: 100 * minute }
  const savedAt = new Date(90 * minute).toISOString()

  it("waits for the saved answer to reach the person's rate, and longer after a failure", () => {
    expect(nextReadAt({ ...read, savedAt }, 60)).toBe(150 * minute)
    // Old on arrival, as when this computer's clock runs fast.
    expect(nextReadAt({ ...read, savedAt }, 5)).toBe(101 * minute)
    expect(nextReadAt({ ...read, savedAt, problem: "rate_limited" }, 5)).toBe(115 * minute)
    expect(nextReadAt({ ...read, savedAt: null, problem: "no_access" }, 5)).toBe(115 * minute)
  })
})

describe("keepDocumentOrder", () => {
  it("never moves a widget already in the page", () => {
    const first = keepDocumentOrder([], ["a", "b", "c"])
    expect(keepDocumentOrder(first, ["c", "a", "b"])).toBe(first)
    expect(keepDocumentOrder(first, ["d", "c", "a"])).toEqual(["a", "c", "d"])
  })
})
