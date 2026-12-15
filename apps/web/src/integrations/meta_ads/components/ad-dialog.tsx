// apps/web/src/integrations/meta_ads/components/ad-dialog.tsx

import { ChevronLeftIcon, ChevronRightIcon } from "lucide-react"
import type { ComponentProps } from "react"

import { Button } from "@/components/ui/button"
import { SettingsDialog } from "@/integrations/ads/components/settings-dialog"
import { AdEditor } from "@/integrations/meta_ads/components/ad-editor"

/** One ad's editor in a modal over the ads table, with arrows to the ads before and after it. */
export function AdDialog({
  onClose,
  onSelect,
  ...editor
}: Omit<ComponentProps<typeof AdEditor>, "live"> & {
  onClose: () => void
  onSelect: (index: number) => void
}) {
  const { ad } = editor.row
  const count = editor.args.ads.length
  return (
    <SettingsDialog
      eyebrow={count > 1 ? `Ad ${String(ad.index + 1)} of ${String(count)}` : "Ad"}
      onClose={onClose}
      status={
        count > 1 ? (
          <div className="flex shrink-0 gap-2">
            <Button
              aria-label="Previous ad"
              disabled={ad.index === 0}
              onClick={() => {
                onSelect(ad.index - 1)
              }}
              size="icon"
              type="button"
              variant="outline"
            >
              <ChevronLeftIcon />
            </Button>
            <Button
              aria-label="Next ad"
              disabled={ad.index === count - 1}
              onClick={() => {
                onSelect(ad.index + 1)
              }}
              size="icon"
              type="button"
              variant="outline"
            >
              <ChevronRightIcon />
            </Button>
          </div>
        ) : null
      }
      title={ad.name || "Unnamed ad"}
    >
      <div className="p-5">
        <AdEditor key={ad.index} {...editor} />
      </div>
    </SettingsDialog>
  )
}
