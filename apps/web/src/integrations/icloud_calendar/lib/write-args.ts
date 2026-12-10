// apps/web/src/integrations/icloud_calendar/lib/write-args.ts

import type { CalendarEventDraft } from "@/components/tool-ui/calendar/calendar-event-list"
import { isLocalDateTime } from "@/components/tool-ui/calendar/calendar-time"
import {
  eventTimesProblem,
  optionalAttendees,
  optionalText,
  optionalTime,
} from "@/integrations/calendar-writes"
import { isRecord } from "@/lib/guards"

export type ICloudEventReference = {
  calendarId: string
  href: string
  label: string
  recurrenceId: string | null
  uid: string
}

export type ICloudCreateEventArgs = CalendarEventDraft & {
  attendees: string[]
  end: string
  start: string
  title: string
}
export type ICloudUpdateEventArgs = CalendarEventDraft & { event: ICloudEventReference }
export type ICloudCancelArgs = { event: ICloudEventReference }

function text(value: unknown): string | null {
  return typeof value === "string" && value ? value : null
}

export function icloudEventReference(value: unknown): ICloudEventReference | null {
  if (!isRecord(value) || value["entity_kind"] !== "icloud_event") return null
  const calendarId = text(value["calendar_id"])
  const href = text(value["href"])
  const uid = text(value["uid"])
  if (!calendarId || !href || !uid) return null
  const label = typeof value["label"] === "string" ? value["label"].trim() : ""
  return {
    calendarId,
    href,
    label: label || "iCloud event",
    recurrenceId: text(value["recurrence_id"]),
    uid,
  }
}

export function icloudCreateEventArgs(value: unknown): ICloudCreateEventArgs | null {
  if (!isRecord(value)) return null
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

export function icloudUpdateEventArgs(value: unknown): ICloudUpdateEventArgs | null {
  if (!isRecord(value)) return null
  const event = icloudEventReference(value["event"])
  const title = optionalText(value["subject"])
  const start = optionalTime(value["start"])
  const end = optionalTime(value["end"])
  const timeZone = optionalText(value["time_zone"])
  const attendees = optionalAttendees(value["attendees"])
  const location = optionalText(value["location"])
  if (
    !event ||
    [title, start, end, timeZone, attendees, location].some((item) => item === undefined)
  ) {
    return null
  }
  return {
    allDay: false,
    attendees: attendees ?? null,
    end: end ?? null,
    event,
    location: location ?? null,
    online: null,
    start: start ?? null,
    timeZone: timeZone ?? null,
    title: title ?? null,
  }
}

export function validateICloudCreateEventArgs(value: unknown): string | null {
  return eventTimesProblem(icloudCreateEventArgs(value))
}

export function validateICloudUpdateEventArgs(value: unknown): string | null {
  return eventTimesProblem(icloudUpdateEventArgs(value))
}

export function icloudCancelArgs(value: unknown): ICloudCancelArgs | null {
  const event = isRecord(value) ? icloudEventReference(value["event"]) : null
  return event ? { event } : null
}
