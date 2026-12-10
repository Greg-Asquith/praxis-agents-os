// apps/web/src/integrations/icloud_calendar/lib/events.ts

import { isLocalDateTime } from "@/components/tool-ui/calendar/calendar-time"
import { nodeText } from "@/components/tool-ui/untrusted-node"
import { isNonNegativeInteger, isRecord } from "@/lib/guards"

const DATE = /^\d{4}-\d{2}-\d{2}$/

export const RESPONSE_LABELS: Record<string, string> = {
  accepted: "Accepted",
  declined: "Declined",
  delegated: "Delegated",
  needs_action: "No Response",
  tentative: "Tentative",
}

export type ICloudEvent = {
  allDay: boolean
  attendeeCount: number
  end: string
  key: string
  location: string
  organizer: string | null
  private: boolean
  recurring: boolean
  start: string
  status: string
  subject: string
  timeZone: string
}

type ICloudAttendee = { label: string; status: string }

export type ICloudEventDetail = ICloudEvent & {
  attendees: ICloudAttendee[]
  body: string
  recurrence: string | null
  truncated: boolean
}

export type ICloudEvents = { events: ICloudEvent[]; timeZone: string }

// The API sends times with the list zone's offset and all-day dates bare; the calendar kit
// formats zone-local wall-clock times, so both become local date-times here.
function wallClock(value: unknown, allDay: boolean): string | null {
  if (typeof value !== "string") return null
  const local = allDay && DATE.test(value) ? `${value}T00:00:00` : value.slice(0, 19)
  return isLocalDateTime(local) ? local : null
}

function person(value: unknown): string | null {
  if (!isRecord(value)) return null
  const address = nodeText(value["address"])
  const name = nodeText(value["name"])?.trim()
  if (address === null) return null
  return name && name !== address ? `${name} <${address}>` : address
}

function list<T>(value: unknown, parse: (item: unknown) => T | null): T[] | null {
  if (!Array.isArray(value)) return null
  const items: T[] = []
  for (const item of value) {
    const parsed = parse(item)
    if (parsed === null) return null
    items.push(parsed)
  }
  return items
}

function event(value: unknown, timeZone: string): ICloudEvent | null {
  if (!isRecord(value) || !isRecord(value["reference"])) return null
  const { reference } = value
  const allDay = value["is_all_day"] === true
  const start = wallClock(value["start"], allDay)
  const end = wallClock(value["end"], allDay)
  const subject = nodeText(value["subject"])
  const location = nodeText(value["location"])
  if (
    typeof reference["href"] !== "string" ||
    start === null ||
    end === null ||
    subject === null ||
    location === null ||
    !isNonNegativeInteger(value["attendee_count"])
  )
    return null
  const occurrence =
    typeof reference["recurrence_id"] === "string" ? reference["recurrence_id"] : ""
  return {
    allDay,
    attendeeCount: value["attendee_count"],
    end,
    key: `${reference["href"]}#${occurrence}`,
    location,
    organizer: value["organizer"] === null ? null : person(value["organizer"]),
    private: value["sensitivity"] === "private" || value["sensitivity"] === "confidential",
    recurring: value["is_recurring"] === true,
    start,
    status: typeof value["status"] === "string" ? value["status"] : "confirmed",
    subject,
    timeZone,
  }
}

function attendee(value: unknown): ICloudAttendee | null {
  const label = person(value)
  if (label === null || !isRecord(value)) return null
  return {
    label,
    status: typeof value["status"] === "string" ? value["status"] : "needs_action",
  }
}

export function parseEvents(value: unknown): ICloudEvents | null {
  if (!isRecord(value) || typeof value["time_zone"] !== "string") return null
  const timeZone = value["time_zone"]
  const events = list(value["events"], (item) => event(item, timeZone))
  return events ? { events, timeZone } : null
}

export function parseEventDetail(value: unknown): ICloudEventDetail | null {
  if (!isRecord(value) || typeof value["time_zone"] !== "string") return null
  const summary = event(value, value["time_zone"])
  const body = nodeText(value["body"])
  const attendees = list(value["attendees"], attendee)
  if (!summary || body === null || attendees === null) return null
  return {
    ...summary,
    attendees,
    body,
    recurrence:
      typeof value["recurrence_summary"] === "string" ? value["recurrence_summary"] : null,
    truncated: value["truncated"] === true,
  }
}
