// apps/web/src/integrations/ads/components/settings-summary.tsx

import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

/** One object's name and settings on one line, with the button that opens them in a modal. */
export function SettingsSummary({
  action,
  summary,
  title,
  tone = "neutral",
}: {
  action: ReactNode
  summary: ReactNode
  title: string
  tone?: "neutral" | "error"
}) {
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border px-4 py-3">
      <div className="grid min-w-0 flex-1 basis-60 gap-0.5">
        <p className="text-sm font-medium wrap-anywhere">{title}</p>
        <p
          className={cn("text-sm", tone === "error" ? "text-destructive" : "text-muted-foreground")}
        >
          {summary}
        </p>
      </div>
      {action}
    </div>
  )
}
