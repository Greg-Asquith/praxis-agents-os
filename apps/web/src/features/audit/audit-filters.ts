// apps/web/src/features/audit/audit-filters.ts

import { formatDay, parseDay, type DayRange } from "@/components/ui/date-range-picker"
import type { ListAuditEventsParams } from "@/features/audit/api/list-audit-events"

export type AuditFilterOption = { label: string; value: string }

export type AuditDateRange = "today" | "7" | "30" | "all" | "custom"

export type AuditFilters = {
  // Empty for every app, "system" for platform activity, or a provider key.
  app: string
  // First and last day of a custom range as YYYY-MM-DD, empty for the other ranges.
  customFrom: string
  customTo: string
  needsAttention: boolean
  range: AuditDateRange
  search: string
  // Empty for people and agents, "person", "agent", "automatic", or a member's user ID.
  who: string
}

export const SYSTEM_APP_FILTER = "system"

export const EMPTY_AUDIT_FILTERS: AuditFilters = {
  app: "",
  customFrom: "",
  customTo: "",
  needsAttention: false,
  range: "7",
  search: "",
  who: "",
}

export function isAuditFilterEmpty(filters: AuditFilters) {
  return (Object.keys(EMPTY_AUDIT_FILTERS) as (keyof AuditFilters)[]).every(
    (key) => filters[key] === EMPTY_AUDIT_FILTERS[key]
  )
}

// The days a range covers today, which is where Custom Range starts from.
export function auditRangeDays(range: AuditDateRange, now = new Date()): DayRange {
  const first = new Date(now)
  first.setDate(first.getDate() - (range === "today" ? 0 : range === "7" ? 7 : 30))
  return { from: formatDay(first), to: formatDay(now) }
}

export function auditQueryFilters(filters: AuditFilters, now = new Date()): ListAuditEventsParams {
  const actorKind =
    filters.who === "person" || filters.who === "agent" || filters.who === "automatic"
      ? filters.who
      : undefined
  return {
    actorKind,
    actorUserId: actorKind ? undefined : filters.who || undefined,
    // Background upkeep shows only when asked for, or when it went wrong.
    hideRoutineAutomatic: filters.who === "" ? true : undefined,
    needsAttention: filters.needsAttention ? true : undefined,
    search: filters.search.trim() || undefined,
    systemOnly: filters.app === SYSTEM_APP_FILTER ? true : undefined,
    toolProvider: filters.app === SYSTEM_APP_FILTER ? undefined : filters.app || undefined,
    ...occurredBounds(filters, now),
  }
}

// Ranges run from local midnight, so the query key stays stable through the day.
function occurredBounds(filters: AuditFilters, now: Date) {
  if (filters.range === "all") return {}
  if (filters.range !== "custom") {
    return { occurredAfter: parseDay(auditRangeDays(filters.range, now).from).toISOString() }
  }
  const dayAfterLast = parseDay(filters.customTo)
  dayAfterLast.setDate(dayAfterLast.getDate() + 1)
  return {
    occurredAfter: parseDay(filters.customFrom).toISOString(),
    occurredBefore: dayAfterLast.toISOString(),
  }
}
