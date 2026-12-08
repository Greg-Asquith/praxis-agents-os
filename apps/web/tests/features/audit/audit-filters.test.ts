// apps/web/tests/features/audit/audit-filters.test.ts

import { describe, expect, it } from "vitest"

import { auditQueryFilters, EMPTY_AUDIT_FILTERS } from "@/features/audit/audit-filters"

describe("auditQueryFilters", () => {
  it("covers both chosen days of a custom range in local time", () => {
    const params = auditQueryFilters({
      ...EMPTY_AUDIT_FILTERS,
      customFrom: "2026-11-01",
      customTo: "2026-11-30",
      range: "custom",
    })

    expect(params.occurredAfter).toBe(new Date(2026, 10, 1).toISOString())
    expect(params.occurredBefore).toBe(new Date(2026, 11, 1).toISOString())
  })

  it("hides routine upkeep by default and sends a member as the actor", () => {
    const now = new Date(2026, 11, 8, 15, 30)

    expect(auditQueryFilters(EMPTY_AUDIT_FILTERS, now)).toMatchObject({
      hideRoutineAutomatic: true,
      occurredAfter: new Date(2026, 11, 1).toISOString(),
    })
    expect(auditQueryFilters({ ...EMPTY_AUDIT_FILTERS, who: "user-1" }, now)).toMatchObject({
      actorKind: undefined,
      actorUserId: "user-1",
      hideRoutineAutomatic: undefined,
    })
  })
})
