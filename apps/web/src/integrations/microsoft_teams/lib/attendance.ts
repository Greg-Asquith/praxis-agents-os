// apps/web/src/integrations/microsoft_teams/lib/attendance.ts

import { nodeText } from "@/components/tool-ui/untrusted-node"
import type { DataRow } from "@/components/ui/data-table"
import { isDateTimeString, isNonNegativeInteger, isRecord } from "@/lib/guards"

export type TeamsAttendance = {
  /** When the meeting was scheduled to end, as an instant. */
  end: string
  hasMore: boolean
  /** Why there is nothing to show, when the meeting has no attendance report. */
  missing: string | null
  participants: DataRow[]
  /** When the meeting was scheduled to start, as an instant. */
  start: string
  subject: string
}

const ROLE_LABELS: Record<string, string> = {
  attendee: "Attendee",
  organizer: "Organiser",
  presenter: "Presenter",
}

function participant(value: unknown): DataRow | null {
  if (!isRecord(value)) return null
  const name = nodeText(value["name"])
  const email = nodeText(value["email"])
  const role = value["role"]
  const seconds = value["total_seconds"]
  if (name === null || email === null || typeof role !== "string" || !isNonNegativeInteger(seconds))
    return null
  const moment = (key: string) => (typeof value[key] === "string" ? value[key] : null)
  return {
    email: email || null,
    first_join: moment("first_join"),
    last_leave: moment("last_leave"),
    name: name.trim() || email || "Unknown",
    role: ROLE_LABELS[role] ?? null,
    total_seconds: seconds,
  }
}

export function parseAttendance(value: unknown): TeamsAttendance | null {
  if (!isRecord(value) || !Array.isArray(value["participants"])) return null
  const subject = nodeText(value["subject"])
  const { detail, end, outcome, start } = value
  if (
    subject === null ||
    !isDateTimeString(start) ||
    !isDateTimeString(end) ||
    (outcome !== "attendance" && outcome !== "no_attendance")
  )
    return null
  const participants: DataRow[] = []
  for (const item of value["participants"]) {
    const parsed = participant(item)
    if (parsed === null) return null
    participants.push(parsed)
  }
  return {
    end,
    hasMore: value["has_more"] === true,
    missing:
      outcome === "attendance"
        ? null
        : typeof detail === "string"
          ? detail
          : "No attendance report was found for this meeting.",
    participants,
    start,
    subject,
  }
}
