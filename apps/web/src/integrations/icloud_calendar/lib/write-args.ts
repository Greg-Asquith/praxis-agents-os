// apps/web/src/integrations/icloud_calendar/lib/write-args.ts

import type { CalendarEventDraft } from "@/components/tool-ui/calendar/calendar-event-list"
import {
  createEventDraft,
  eventTimesProblem,
  updateEventDraft,
} from "@/integrations/calendar-writes"
import { isRecord } from "@/lib/guards"

export type ICloudEventReference = {
  calendarId: string
  href: string
  label: string
  recurrenceId: string | null
  uid: string
}

type ICloudCreateEventArgs = NonNullable<ReturnType<typeof createEventDraft>>
type ICloudUpdateEventArgs = CalendarEventDraft & { event: ICloudEventReference }
type ICloudCancelArgs = { event: ICloudEventReference }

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
  return isRecord(value) ? createEventDraft(value) : null
}

export function icloudUpdateEventArgs(value: unknown): ICloudUpdateEventArgs | null {
  if (!isRecord(value)) return null
  const event = icloudEventReference(value["event"])
  const draft = updateEventDraft(value)
  return event && draft ? { ...draft, event } : null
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
