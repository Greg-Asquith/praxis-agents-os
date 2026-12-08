// apps/web/tests/features/usage/usage-range.test.ts

import { describe, expect, it } from "vitest"

import { customUsageRange, usageRangeDays } from "@/features/usage/usage-range"

describe("customUsageRange", () => {
  it("covers both chosen days in UTC and reads back as the same days", () => {
    const range = customUsageRange({ from: "2026-11-01", to: "2026-11-30" })

    expect(range).toEqual({ from: "2026-11-01T00:00:00.000Z", to: "2026-12-01T00:00:00.000Z" })
    expect(usageRangeDays(range)).toEqual({ from: "2026-11-01", to: "2026-11-30" })
  })
})
