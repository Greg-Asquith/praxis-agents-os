// apps/web/src/integrations/ads/components/settings-dialog.tsx

import type { ReactNode } from "react"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "@/components/ui/dialog"
import { cn } from "@/lib/utils"

/**
 * One campaign, ad set, or ad's settings in a wide modal over its card. Edits apply as they're
 * made, so the only way out is Done. Mount it only while open, so it never outlives what it edits.
 */
export function SettingsDialog({
  actions = null,
  children,
  eyebrow,
  onClose,
  size = "wide",
  status = null,
  title,
}: {
  // Buttons beside Done, such as one that shows an ad set's ads.
  actions?: ReactNode
  children: ReactNode
  // What this is and what it holds, such as "Ad Set · 3 ads".
  eyebrow: string
  onClose: () => void
  // Small for a single setting; wide for sections or an editor.
  size?: "small" | "wide"
  // A short state beside the title, such as a check mark.
  status?: ReactNode
  title: string
}) {
  return (
    <Dialog
      onOpenChange={(next) => {
        if (!next) onClose()
      }}
      open
    >
      <DialogContent
        className={cn(
          "flex max-h-[90vh] flex-col gap-0 overflow-hidden p-0",
          size === "small" ? "sm:max-w-xl" : "sm:max-w-5xl"
        )}
      >
        <div className="flex min-w-0 items-start gap-3 border-b py-4 pr-12 pl-5">
          <div className="grid min-w-0 flex-1 gap-1">
            <DialogDescription className="text-xs font-medium">{eyebrow}</DialogDescription>
            <DialogTitle className="text-lg leading-snug font-semibold wrap-anywhere">
              {title}
            </DialogTitle>
          </div>
          {status}
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">{children}</div>
        <div className="bg-muted/50 flex flex-wrap items-center gap-2 border-t px-5 py-3">
          <p className="text-muted-foreground mr-auto text-sm">
            Changes save to the draft as you make them.
          </p>
          {actions}
          <DialogClose render={<Button type="button" />}>Done</DialogClose>
        </div>
      </DialogContent>
    </Dialog>
  )
}
