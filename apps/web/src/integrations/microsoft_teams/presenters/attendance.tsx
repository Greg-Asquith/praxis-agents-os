// apps/web/src/integrations/microsoft_teams/presenters/attendance.tsx

import { EmptyResult } from "@/components/tool-ui/empty-result"
import { DataTable, type DataColumn } from "@/components/ui/data-table"
import { TeamsMeetingHeading } from "@/integrations/microsoft_teams/components/meeting-heading"
import { parseAttendance } from "@/integrations/microsoft_teams/lib/attendance"
import { microsoftTeamsProvider } from "@/integrations/microsoft_teams/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"

const COLUMNS: DataColumn[] = [
  { key: "name", kind: "text", label: "Name", width: "auto" },
  { key: "email", kind: "text", label: "Email" },
  { key: "role", kind: "badge", label: "Role" },
  { key: "total_seconds", kind: "number", label: "Time in Meeting", unit: "seconds" },
  { key: "first_join", kind: "datetime", label: "First Joined" },
  { key: "last_leave", kind: "datetime", label: "Last Left" },
]
const PERSON_NOUN = ["person", "people"] as const

export const microsoftTeamsGetAttendancePresenter = defineIntegrationReadPresenter(
  microsoftTeamsProvider,
  {
    ariaLabel: "Get Teams Attendance results",
    emptyLabel: "No account returned this meeting.",
    heading: "Get Teams Attendance",
    parseResult: parseAttendance,
    progressLabel: "Getting attendance…",
    render: (attendance) => (
      <div className="grid min-w-0 gap-3">
        <TeamsMeetingHeading meeting={attendance} />
        {attendance.missing !== null ? (
          <EmptyResult>{attendance.missing}</EmptyResult>
        ) : attendance.participants.length === 0 ? (
          <EmptyResult>Teams recorded nobody in this meeting.</EmptyResult>
        ) : (
          <DataTable
            columns={COLUMNS}
            exportFilename="teams-attendance.csv"
            rowNoun={PERSON_NOUN}
            rows={attendance.participants}
            truncationNote={
              attendance.hasMore ? "Showing the 500 people who attended longest." : null
            }
          />
        )}
      </div>
    ),
    tool: "microsoft_teams_get_attendance",
  }
)
