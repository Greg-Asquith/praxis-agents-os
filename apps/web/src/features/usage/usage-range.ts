// apps/web/src/features/usage/usage-range.ts

import type { DayRange } from "@/components/ui/date-range-picker"
import type { UsageRange } from "@/features/usage/types"

export type UsagePeriod = "7" | "30" | "90" | "custom"

// The API rejects ranges longer than this.
export const MAX_USAGE_RANGE_DAYS = 92
const DAY_MS = 24 * 60 * 60 * 1000

export function presetUsageRange(anchor: Date, days: number): UsageRange {
  return {
    from: new Date(anchor.getTime() - days * DAY_MS).toISOString(),
    to: anchor.toISOString(),
  }
}

// Chosen days are UTC days to match the daily chart, and both are included.
export function customUsageRange(days: DayRange): UsageRange {
  return {
    from: new Date(`${days.from}T00:00:00Z`).toISOString(),
    to: new Date(Date.parse(`${days.to}T00:00:00Z`) + DAY_MS).toISOString(),
  }
}

export function usageRangeDays(range: UsageRange): DayRange {
  return {
    from: range.from.slice(0, 10),
    to: new Date(Date.parse(range.to) - 1).toISOString().slice(0, 10),
  }
}

export function usagePeriodLabel(period: UsagePeriod, range: UsageRange) {
  if (period !== "custom") return `last ${period} days`
  return new Intl.DateTimeFormat(undefined, {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
    year: "numeric",
  }).formatRange(new Date(range.from), new Date(Date.parse(range.to) - 1))
}
