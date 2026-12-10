// apps/web/src/integrations/calendar-writes.ts

import type { CalendarEventDraft } from "@/components/tool-ui/calendar/calendar-event-list"
import {
  formatLocalDay,
  formatLocalRange,
  isLocalDateTime,
  timeZoneLabel,
} from "@/components/tool-ui/calendar/calendar-time"
import type { FanOutDetail } from "@/components/tool-ui/fan-out-shell"
import { safeHttpUrl } from "@/components/tool-ui/field-resolution"
import type { MessageOutcome } from "@/components/tool-ui/message-outcome"
import { nodeText } from "@/components/tool-ui/untrusted-node"
import { compactDetails } from "@/integrations/tool-details"
import { isNullableString, isOneOf, isRecord, isStringArray } from "@/lib/guards"

export type CalendarWriteResult = {
  action: string
  detail: string | null
  joinUrl: string | null
  outcome: MessageOutcome
  url: string | null
}

type CreateEventDraft = CalendarEventDraft & {
  attendees: string[]
  end: string
  start: string
  title: string
}

const OUTCOMES: ReadonlySet<MessageOutcome> = new Set(["applied", "failed", "unverified"])

// Optional write arguments: null when absent, undefined when present but malformed.
export function optionalText(value: unknown): string | null | undefined {
  if (value == null) return null
  return typeof value === "string" ? value : undefined
}

function optionalTime(value: unknown): string | null | undefined {
  if (value == null) return null
  return isLocalDateTime(value) ? value : undefined
}

function optionalAttendees(value: unknown): string[] | null | undefined {
  if (value == null) return null
  return isStringArray(value) ? value : undefined
}

// The fields every provider's create call shares; online is the provider's to set.
export function createEventDraft(value: Record<string, unknown>): CreateEventDraft | null {
  const { start, end } = value
  const title = value["subject"]
  const attendees = optionalAttendees(value["attendees"])
  const timeZone = optionalText(value["time_zone"])
  const location = optionalText(value["location"])
  if (
    typeof title !== "string" ||
    !isLocalDateTime(start) ||
    !isLocalDateTime(end) ||
    attendees === undefined ||
    timeZone === undefined ||
    location === undefined
  ) {
    return null
  }
  return {
    allDay: value["is_all_day"] === true,
    attendees: attendees ?? [],
    end,
    location,
    online: null,
    start,
    timeZone,
    title,
  }
}

export function updateEventDraft(value: Record<string, unknown>): CalendarEventDraft | null {
  const title = optionalText(value["subject"])
  const start = optionalTime(value["start"])
  const end = optionalTime(value["end"])
  const timeZone = optionalText(value["time_zone"])
  const attendees = optionalAttendees(value["attendees"])
  const location = optionalText(value["location"])
  if ([title, start, end, timeZone, attendees, location].some((item) => item === undefined)) {
    return null
  }
  return {
    allDay: false,
    attendees: attendees ?? null,
    end: end ?? null,
    location: location ?? null,
    online: null,
    start: start ?? null,
    timeZone: timeZone ?? null,
    title: title ?? null,
  }
}

// Applied results must name the event; a failed create has none.
export function calendarWriteResult(
  value: unknown,
  eventReference: (value: unknown) => unknown
): CalendarWriteResult | null {
  if (!isRecord(value) || !isOneOf(OUTCOMES, value["outcome"])) return null
  const event = value["event"] ?? null
  const detail = value["detail"] ?? null
  if (
    (event === null ? value["outcome"] === "applied" : !eventReference(event)) ||
    typeof value["action"] !== "string" ||
    !isNullableString(detail)
  ) {
    return null
  }
  return {
    action: value["action"],
    detail,
    joinUrl: safeHttpUrl(nodeText(value["join_url"])),
    outcome: value["outcome"],
    url: safeHttpUrl(nodeText(value["web_link"])),
  }
}

// Fields the card's options line replaces, and the calendar picker when there is one calendar.
export function createEventFields<Field extends { key: string }>(
  fields: Field[],
  args: unknown,
  hidden: ReadonlySet<string>
): Field[] {
  const single = isRecord(args) && args["_calendar_choice"] === false
  return fields.filter((field) => !hidden.has(field.key) && !(single && field.key === "calendar"))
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

// Mirrors the server rules, so the card explains a refused event before approval.
export function eventTimesProblem(draft: CalendarEventDraft | null): string | null {
  if (!draft) return null
  if ((draft.start === null) !== (draft.end === null)) return "Set Start and End together."
  if (draft.start === null || draft.end === null) {
    return draft.timeZone ? "Set Start and End to change the time zone." : null
  }
  const [start, end] = [draft.start, draft.end].map((time) =>
    time.length === 16 ? `${time}:00` : time
  ) as [string, string]
  if (end <= start) return "End must be after Start."
  if (draft.allDay && !(start.endsWith("T00:00:00") && end.endsWith("T00:00:00"))) {
    return "An all-day event starts and ends at midnight."
  }
  return null
}
