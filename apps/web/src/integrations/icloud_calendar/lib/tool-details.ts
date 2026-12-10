// apps/web/src/integrations/icloud_calendar/lib/tool-details.ts

import { formatLocalDay, formatLocalTime } from "@/components/tool-ui/calendar/calendar-time"
import type { FanOutDetail } from "@/components/tool-ui/fan-out-shell"
import { compactDetails, stringArg, stringDetail } from "@/integrations/tool-details"

export function listEventsDetails(args: unknown): FanOutDetail[] {
  const start = stringArg(args, "start")
  const end = stringArg(args, "end")
  const format = (value: string) => `${formatLocalDay(value)}, ${formatLocalTime(value)}`
  return compactDetails([
    { label: "When", value: start && end ? `${format(start)} to ${format(end)}` : "Today" },
    stringDetail(args, "query", "Search"),
    { label: "Time Zone", value: stringArg(args, "time_zone") ?? "Calendar time zone" },
  ])
}
