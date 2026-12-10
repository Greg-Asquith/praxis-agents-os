// apps/web/src/integrations/outlook_calendar/lib/write-args.ts

import type { CalendarEventDraft } from "@/components/tool-ui/calendar/calendar-event-list"
import {
  createEventDraft,
  eventTimesProblem,
  optionalText,
  updateEventDraft,
} from "@/integrations/calendar-writes"
import { isRecord } from "@/lib/guards"

export type OutlookEventReference = { calendarId: string; eventId: string; label: string }

export type OutlookCreateEventArgs = CalendarEventDraft & {
  attendees: string[]
  end: string
  online: boolean
  showAs: string
  start: string
  title: string
}
export type OutlookUpdateEventArgs = CalendarEventDraft & { event: OutlookEventReference }
export type OutlookRespondArgs = {
  comment: string
  event: OutlookEventReference
  response: "accept" | "decline" | "tentative"
  sendResponse: boolean
}
export type OutlookCancelArgs = { comment: string; event: OutlookEventReference }

const RESPONSES = new Set(["accept", "decline", "tentative"])

export function outlookEventReference(value: unknown): OutlookEventReference | null {
  if (
    !isRecord(value) ||
    value["entity_kind"] !== "outlook_event" ||
    typeof value["calendar_id"] !== "string" ||
    !value["calendar_id"] ||
    typeof value["event_id"] !== "string" ||
    !value["event_id"]
  ) {
    return null
  }
  const label = typeof value["label"] === "string" ? value["label"].trim() : ""
  return {
    calendarId: value["calendar_id"],
    eventId: value["event_id"],
    label: label || "Outlook event",
  }
}

export function outlookCreateEventArgs(value: unknown): OutlookCreateEventArgs | null {
  if (!isRecord(value)) return null
  const draft = createEventDraft(value)
  if (!draft) return null
  return {
    ...draft,
    online: value["is_online_meeting"] === true,
    showAs: typeof value["show_as"] === "string" ? value["show_as"] : "busy",
  }
}

export function outlookUpdateEventArgs(value: unknown): OutlookUpdateEventArgs | null {
  if (!isRecord(value)) return null
  const event = outlookEventReference(value["event"])
  const draft = updateEventDraft(value)
  return event && draft ? { ...draft, event } : null
}

export function validateOutlookUpdateEventArgs(value: unknown): string | null {
  return eventTimesProblem(outlookUpdateEventArgs(value))
}

export function validateOutlookCreateEventArgs(value: unknown): string | null {
  return eventTimesProblem(outlookCreateEventArgs(value))
}

export function outlookRespondArgs(value: unknown): OutlookRespondArgs | null {
  if (!isRecord(value)) return null
  const event = outlookEventReference(value["event"])
  const response = value["response"]
  const comment = optionalText(value["comment"])
  if (!event || typeof response !== "string" || !RESPONSES.has(response) || comment === undefined) {
    return null
  }
  return {
    comment: comment ?? "",
    event,
    response: response as OutlookRespondArgs["response"],
    sendResponse: value["send_response"] !== false,
  }
}

export function outlookCancelArgs(value: unknown): OutlookCancelArgs | null {
  if (!isRecord(value)) return null
  const event = outlookEventReference(value["event"])
  const comment = optionalText(value["comment"])
  return event && comment !== undefined ? { comment: comment ?? "", event } : null
}
