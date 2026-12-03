// apps/web/src/integrations/microsoft_teams/components/meeting-badges.tsx

import { Badge } from "@/components/ui/badge"
import type { TeamsMeeting } from "@/integrations/microsoft_teams/lib/meetings"
import { pluralize } from "@/lib/format"

export function TeamsMeetingBadges({ meeting }: { meeting: TeamsMeeting }) {
  return (
    <>
      <Badge variant="outline">
        {meeting.isOrganizer ? "You Organised" : `Organiser: ${meeting.organizer || "Unknown"}`}
      </Badge>
      <Badge variant="secondary">
        {String(meeting.attendeeCount)} {pluralize(meeting.attendeeCount, "Attendee")}
      </Badge>
    </>
  )
}
