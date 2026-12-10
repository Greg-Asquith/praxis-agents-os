// apps/web/src/integrations/calendar-writes.ts

import type { CalendarEventDraft } from "@/components/tool-ui/calendar/calendar-event-list"
import {
  formatLocalDay,
  formatLocalRange,
  isLocalDateTime,
  timeZoneLabel,
} from "@/components/tool-ui/calendar/calendar-time"
import type { FanOutDetail } from "@/components/tool-ui/fan-out-shell"
import { compactDetails } from "@/integrations/tool-details"
import { isStringArray } from "@/lib/guards"

// Optional write arguments: null when absent, undefined when present but malformed.
export function optionalText(value: unknown): string | null | undefined {
  if (value == null) return null
  return typeof value === "string" ? value : undefined
}

export function optionalTime(value: unknown): string | null | undefined {
  if (value == null) return null
  return isLocalDateTime(value) ? value : undefined
}

export function optionalAttendees(value: unknown): string[] | null | undefined {
  if (value == null) return null
  return isStringArray(value) ? value : undefined
}

// Lists only what a write sets, so an update shows its changes and nothing else.
export function eventWriteRows(draft: CalendarEventDraft | null): FanOutDetail[] {
  if (!draft) return []
  const { end, start } = draft
  return compactDetails([
    start && end
      ? {
          label: "When",
          value: `${formatLocalDay(start)}, ${formatLocalRange(start, end, draft.allDay)}`,
        }
      : null,
    start && draft.timeZone ? { label: "Time Zone", value: timeZoneLabel(draft.timeZone) } : null,
    draft.attendees === null
      ? null
      : { label: "Attendees", value: draft.attendees.join(", ") || "No attendees" },
    draft.location ? { label: "Location", value: draft.location } : null,
    draft.online ? { label: "Teams Meeting", value: "Yes" } : null,
  ])
}

// Mirrors the server rule, so the card explains a half-moved or reversed event before approval.
export function eventTimesProblem(draft: CalendarEventDraft | null): string | null {
  if (!draft) return null
  if ((draft.start === null) !== (draft.end === null)) return "Set Start and End together."
  if (draft.start !== null && draft.end !== null && draft.end <= draft.start) {
    return "End must be after Start."
  }
  return null
}
