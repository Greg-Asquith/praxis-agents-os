// apps/web/src/features/home/components/home-widget-read-status.tsx

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { formatDateTime, formatTime } from "@/lib/format"
import { cn } from "@/lib/utils"
import { widgetProblemText, type WidgetReadStatus } from "@/lib/widgets"

// How old a widget's figures are. The widget itself says so when it has none to show.
export function HomeWidgetReadStatus({ reads }: { reads: WidgetReadStatus[] }) {
  const savedAt = reads
    .flatMap((read) => read.savedAt ?? [])
    .toSorted((one, other) => Date.parse(one) - Date.parse(other))[0]
  if (!savedAt) {
    return null
  }
  const problem = reads.find((read) => read.problem !== null)?.problem
  return (
    <Tooltip>
      <TooltipTrigger
        className={cn(
          "shrink-0 cursor-default text-[11px]",
          problem ? "text-warning-text" : "text-muted-foreground"
        )}
      >
        {problem ? "Out of Date" : timeOrDate(savedAt)}
      </TooltipTrigger>
      <TooltipContent>
        {problem ? `${widgetProblemText(problem)} ` : ""}Updated {formatDateTime(savedAt)}.
      </TooltipContent>
    </Tooltip>
  )
}

// The time for today, and the date for any other day.
function timeOrDate(value: string) {
  if (new Date(value).toDateString() === new Date().toDateString()) {
    return formatTime(value)
  }
  return new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short" }).format(
    new Date(value)
  )
}
