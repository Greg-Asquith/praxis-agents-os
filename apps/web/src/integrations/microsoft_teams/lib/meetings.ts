// apps/web/src/integrations/microsoft_teams/lib/meetings.ts

import { isLocalDateTime } from "@/components/tool-ui/calendar/calendar-time"
import { nodeText } from "@/components/tool-ui/untrusted-node"
import { isNonNegativeInteger, isRecord } from "@/lib/guards"

export type TeamsMeeting = {
  attendeeCount: number
  end: string
  eventId: string
  isOrganizer: boolean
  organizer: string
  start: string
  subject: string
  timeZone: string
}

export type TeamsMeetings = { hasMore: boolean; meetings: TeamsMeeting[] }

function meeting(value: unknown): TeamsMeeting | null {
  if (!isRecord(value) || !isRecord(value["reference"]) || !isRecord(value["organizer"])) {
    return null
  }
  const eventId = value["reference"]["event_id"]
  const subject = nodeText(value["subject"])
  const name = nodeText(value["organizer"]["name"])
  const address = nodeText(value["organizer"]["address"])
  const { start, end } = value
  if (
    typeof eventId !== "string" ||
    subject === null ||
    name === null ||
    address === null ||
    !isLocalDateTime(start) ||
    !isLocalDateTime(end) ||
    typeof value["time_zone"] !== "string" ||
    !isNonNegativeInteger(value["attendee_count"])
  )
    return null
  return {
    attendeeCount: value["attendee_count"],
    end,
    eventId,
    isOrganizer: value["is_organizer"] === true,
    organizer: name.trim() || address,
    start,
    subject,
    timeZone: value["time_zone"],
  }
}

export function parseMeetings(value: unknown): TeamsMeetings | null {
  if (!isRecord(value) || !Array.isArray(value["meetings"])) return null
  const meetings: TeamsMeeting[] = []
  for (const item of value["meetings"]) {
    const parsed = meeting(item)
    if (parsed === null) return null
    meetings.push(parsed)
  }
  return { hasMore: value["has_more"] === true, meetings }
}
