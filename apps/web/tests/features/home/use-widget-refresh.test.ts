// apps/web/tests/features/home/use-widget-refresh.test.ts

import { describe, expect, it } from "vitest"

import { nextReadAt } from "@/features/home/use-widget-refresh"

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
