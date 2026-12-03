// apps/web/src/integrations/microsoft_teams/components/meeting-heading.tsx

import type { ReactNode } from "react"

import { formatDateTime, formatTime } from "@/lib/format"

type Meeting = { end: string; start: string; subject: string }

// Shows the end as a time alone when the meeting ends on the day it starts.
function meetingTime({ end, start }: Meeting): string {
  const sameDay = new Date(start).toDateString() === new Date(end).toDateString()
  return `${formatDateTime(start, "full")} to ${sameDay ? formatTime(end) : formatDateTime(end, "full")}`
}

export function TeamsMeetingHeading({
  children,
  meeting,
}: {
  children?: ReactNode
  meeting: Meeting
}) {
  return (
    <div className="flex min-w-0 flex-wrap items-start gap-2">
      <div className="grid min-w-0 flex-1 gap-0.5">
        <p className="text-sm font-medium wrap-break-word">{meeting.subject || "(No subject)"}</p>
        <p className="text-muted-foreground text-xs">{meetingTime(meeting)}</p>
      </div>
      {children}
    </div>
  )
}
