// apps/web/src/integrations/meta_ads/components/field-notes.tsx

import { CircleAlertIcon, TriangleAlertIcon } from "lucide-react"

import type { AdCheck, RowCheck } from "@/integrations/meta_ads/lib/create-ads-checks"
import { cn } from "@/lib/utils"

/** Errors and warnings shown under the field or section they're about. */
export function CheckMessages({ checks }: { checks: readonly AdCheck[] }) {
  if (checks.length === 0) return null
  return (
    <ul className="grid gap-1">
      {checks.map((check) => {
        const Icon = check.level === "error" ? CircleAlertIcon : TriangleAlertIcon
        return (
          <li
            key={`${check.level}:${check.message}`}
            className={cn(
              "flex items-start gap-1.5 text-sm",
              check.level === "error" ? "text-destructive" : "text-warning-text"
            )}
          >
            <Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
            <span>
              <span className="sr-only">{check.level === "error" ? "Error: " : "Warning: "}</span>
              {check.message}
            </span>
          </li>
        )
      })}
    </ul>
  )
}

/** The text's length against Meta's recommendation, which longer text may pass but gets cut off. */
export function LengthCounter({ length, limit }: { length: number; limit: number }) {
  return (
    <span
      className={cn(
        "text-xs whitespace-nowrap tabular-nums",
        length > limit ? "text-warning-text font-medium" : "text-muted-foreground"
      )}
      title={`Meta shows about ${String(limit)} characters before cutting the text off. Longer text is allowed.`}
    >
      {String(length)} of {String(limit)}
    </span>
  )
}

/** A row's most serious check in a few words, and how many more there are. */
export function CheckMark({ check, checks }: { check: RowCheck; checks: readonly AdCheck[] }) {
  if (check === "ready") return <span className="text-muted-foreground text-sm">Ready</span>
  const texts = new Set(
    checks.filter((item) => item.level === check).map((item) => item.label ?? item.message)
  )
  const [first] = texts
  return (
    <span
      className={cn(
        "text-sm wrap-anywhere",
        check === "error" ? "text-destructive" : "text-warning-text"
      )}
    >
      <span className="sr-only">{check === "error" ? "Error: " : "Warning: "}</span>
      {first?.replace(/\.$/, "")}
      {texts.size > 1 ? `, and ${String(texts.size - 1)} more` : null}
    </span>
  )
}
