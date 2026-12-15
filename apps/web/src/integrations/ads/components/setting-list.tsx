// apps/web/src/integrations/ads/components/setting-list.tsx

import type { ReactNode } from "react"

import { EditButton } from "@/integrations/ads/components/edit-button"
import { cn } from "@/lib/utils"

/** Settings as bordered one-line rows, each with a button that opens it in a modal. */
export function SettingList({ ariaLabel, children }: { ariaLabel: string; children: ReactNode }) {
  return (
    <section
      aria-label={ariaLabel}
      className="@container min-w-0 divide-y overflow-hidden rounded-lg border"
    >
      {children}
    </section>
  )
}

export function SettingItem({
  empty = false,
  onEdit,
  problem = null,
  summary,
  title,
}: {
  // True when nothing is set yet, so the button adds rather than edits.
  empty?: boolean
  onEdit: () => void
  // Why the setting blocks approval, shown in place of its value.
  problem?: string | null
  summary: string
  title: string
}) {
  return (
    <div className="flex min-w-0 items-center gap-3 px-3 py-2">
      <div className="grid min-w-0 flex-1 gap-x-3 text-sm @md:grid-cols-[9rem_minmax(0,1fr)]">
        <p className="font-medium">{title}</p>
        <p
          className={cn(
            "wrap-anywhere",
            problem ? "text-destructive" : empty ? "text-muted-foreground" : "text-foreground/80"
          )}
        >
          {problem ?? summary}
        </p>
      </div>
      <EditButton label={empty ? "Add" : "Edit"} name={title} onClick={onEdit} />
    </div>
  )
}
