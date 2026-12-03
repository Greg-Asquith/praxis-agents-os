// apps/web/src/integrations/microsoft_teams/presenters/meetings.tsx

import { CalendarEventList } from "@/components/tool-ui/calendar/calendar-event-list"
import { formatLocalDay, formatLocalTime } from "@/components/tool-ui/calendar/calendar-time"
import { TeamsMeetingBadges } from "@/integrations/microsoft_teams/components/meeting-badges"
import { parseMeetings } from "@/integrations/microsoft_teams/lib/meetings"
import { microsoftTeamsProvider } from "@/integrations/microsoft_teams/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"
import { compactDetails, stringArg } from "@/integrations/tool-details"

function localMoment(value: string) {
  return `${formatLocalDay(value)}, ${formatLocalTime(value)}`
}

export const microsoftTeamsListMeetingsPresenter = defineIntegrationReadPresenter(
  microsoftTeamsProvider,
  {
    ariaLabel: "List Teams Meetings results",
    details: (args) => {
      const start = stringArg(args, "start")
      const end = stringArg(args, "end")
      return compactDetails([
        start && end
          ? { label: "When", value: `${localMoment(start)} to ${localMoment(end)}` }
          : null,
        { label: "Time Zone", value: stringArg(args, "time_zone") ?? "UTC" },
      ])
    },
    emptyLabel: "No accounts were checked.",
    heading: "List Teams Meetings",
    parseResult: parseMeetings,
    progressLabel: "Listing meetings…",
    render: (result, entry) => (
      <div className="grid min-w-0 gap-2">
        <CalendarEventList
          ariaLabel={`Teams meetings for ${entry.displayName}`}
          emptyLabel="No Teams meetings in this time window."
          events={result.meetings.map((meeting) => ({
            allDay: false,
            badges: <TeamsMeetingBadges meeting={meeting} />,
            end: meeting.end,
            key: meeting.eventId,
            location: "",
            start: meeting.start,
            timeZone: meeting.timeZone,
            title: meeting.subject,
          }))}
        />
        {result.hasMore ? (
          <p className="text-muted-foreground text-xs">
            This time window has more meetings. Ask for a shorter window to see the rest.
          </p>
        ) : null}
      </div>
    ),
    tool: "microsoft_teams_list_meetings",
  }
)
