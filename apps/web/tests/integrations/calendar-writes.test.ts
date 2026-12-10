// apps/web/tests/integrations/calendar-writes.test.ts

import { describe, expect, it } from "vitest"

import type { CalendarEventDraft } from "@/components/tool-ui/calendar/calendar-event-list"
import { calendarWriteResult, eventTimesProblem } from "@/integrations/calendar-writes"

const DRAFT: CalendarEventDraft = {
  allDay: false,
  attendees: null,
  end: "2026-12-14T10:00:00",
  location: null,
  online: null,
  start: "2026-12-14T09:00:00",
  timeZone: null,
  title: null,
}

describe("calendar write checks", () => {
  it("refuses an end at or before the start, whichever time format each uses", () => {
    expect(eventTimesProblem(DRAFT)).toBeNull()
    expect(eventTimesProblem({ ...DRAFT, start: "2026-12-14T10:00" })).not.toBeNull()
  })

  it("refuses an all-day event that doesn't run midnight to midnight", () => {
    expect(eventTimesProblem({ ...DRAFT, allDay: true })).not.toBeNull()
    expect(
      eventTimesProblem({
        ...DRAFT,
        allDay: true,
        end: "2026-12-15T00:00:00",
        start: "2026-12-14T00:00",
      })
    ).toBeNull()
  })

  it("refuses half a move and a time zone with no move", () => {
    expect(eventTimesProblem({ ...DRAFT, end: null })).not.toBeNull()
    expect(
      eventTimesProblem({ ...DRAFT, end: null, start: null, timeZone: "Europe/London" })
    ).not.toBeNull()
  })

  it("rejects an applied result that names no event", () => {
    const isEvent = (value: unknown) => value === "event"
    expect(calendarWriteResult({ action: "created", outcome: "applied" }, isEvent)).toBeNull()
    expect(calendarWriteResult({ action: "created", outcome: "failed" }, isEvent)).not.toBeNull()
  })
})
