// apps/web/src/features/home/components/home-widget-read-status.tsx

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { formatCompactDate, formatDateTime } from "@/lib/format"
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
        {problem ? "Out of Date" : formatCompactDate(savedAt)}
      </TooltipTrigger>
      <TooltipContent>
        {problem ? `${widgetProblemText(problem)} ` : ""}Updated {formatDateTime(savedAt)}.
      </TooltipContent>
    </Tooltip>
  )
}
