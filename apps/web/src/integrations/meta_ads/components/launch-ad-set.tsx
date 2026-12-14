// apps/web/src/integrations/meta_ads/components/launch-ad-set.tsx

import type { ReactNode } from "react"

import type { EditedValue } from "@/components/tool-ui/edited-values"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { AdEditor } from "@/integrations/meta_ads/components/ad-editor"
import { CreateAdSetApproval } from "@/integrations/meta_ads/components/ad-set-summary"
import {
  adSetLine,
  adSetEdit,
  adsEdit,
  launchSettingEdit,
  type LaunchArgs,
} from "@/integrations/meta_ads/lib/launch-model"
import type { AdRow } from "@/integrations/meta_ads/lib/create-ads-checks"
import {
  setAdSets,
  type EditedAds,
  type SharedKey,
} from "@/integrations/meta_ads/lib/create-ads-edits"

type EditProps = {
  args: LaunchArgs
  disabled: boolean
  onClose: () => void
  onEdit: (edits: Record<string, EditedValue>) => void
}

/** One ad set's settings in a modal over the list; edits apply to the draft as they're made. */
export function LaunchAdSetDialog({
  adSet,
  args,
  disabled,
  onClose,
  onEdit,
  onShowAds,
}: EditProps & { adSet: LaunchArgs["adSets"][number]; onShowAds: (key: string) => void }) {
  return (
    <LaunchDialog
      description={`Ad set · ${adSetLine(args, adSet.key)}`}
      footer={
        <Button
          onClick={() => {
            onShowAds(adSet.key)
          }}
          type="button"
          variant="outline"
        >
          See Its Ads
        </Button>
      }
      onClose={onClose}
      title={adSet.args.name || "Unnamed ad set"}
    >
      <CreateAdSetApproval
        args={adSet.args}
        disabled={disabled}
        embedded
        onEdit={(edits) => {
          onEdit(adSetEdit(args, adSet.key, edits))
        }}
      />
    </LaunchDialog>
  )
}

/** One ad's text, picture, link, and ad sets in a modal over the ads table. */
export function LaunchAdDialog({
  args,
  disabled,
  onClose,
  onEdit,
  row,
}: EditProps & { row: AdRow }) {
  const editAds = (ads: EditedAds) => {
    onEdit(adsEdit(ads))
  }
  return (
    <LaunchDialog
      description="Praxis preview, not Meta's. Meta reviews each ad after it's built."
      onClose={onClose}
      title={row.ad.name || "Unnamed ad"}
    >
      <AdEditor
        key={row.ad.index}
        args={args.ads}
        count={1}
        disabled={disabled}
        onEdit={editAds}
        onEditSetting={(key: SharedKey, value) => {
          onEdit(launchSettingEdit(args, row.ad.index, key, value))
        }}
        onSelect={() => undefined}
        renderAdSets={(current, id) => (
          <LaunchAdSetPicker
            adSets={args.adSets.map((item) => ({ key: item.key, name: item.args.name }))}
            disabled={disabled}
            id={id}
            onChange={(keys) => {
              editAds(
                setAdSets(
                  args.ads,
                  current.ad.index,
                  keys.map((key) => ({ adset_id: key }))
                )
              )
            }}
            selected={current.ad.adSetIds}
          />
        )}
        row={row}
      />
    </LaunchDialog>
  )
}

function LaunchDialog({
  children,
  description,
  footer = null,
  onClose,
  title,
}: {
  children: ReactNode
  description: string
  footer?: ReactNode
  onClose: () => void
  title: string
}) {
  // Mounted only while open, so the content never outlives what it edits.
  return (
    <Dialog
      onOpenChange={(next) => {
        if (!next) onClose()
      }}
      open
    >
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle className="wrap-anywhere">{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <div className="min-w-0">{children}</div>
        <DialogFooter>
          {footer}
          <DialogClose render={<Button type="button" />}>Done</DialogClose>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/** The ad sets an ad is created in, as checkboxes; an ad always keeps at least one. */
function LaunchAdSetPicker({
  adSets,
  disabled,
  id,
  onChange,
  selected,
}: {
  adSets: readonly { key: string; name: string }[]
  disabled: boolean
  id: string
  onChange: (keys: string[]) => void
  selected: readonly string[]
}) {
  return (
    <div aria-label="Ad sets for this ad" className="grid gap-1.5" id={id} role="group">
      {adSets.map((adSet) => {
        const checked = selected.includes(adSet.key)
        return (
          <label key={adSet.key} className="flex min-h-8 cursor-pointer items-center gap-2 text-sm">
            <Checkbox
              checked={checked}
              disabled={disabled || (checked && selected.length === 1)}
              onCheckedChange={(next) => {
                onChange(
                  adSets
                    .map((item) => item.key)
                    .filter((key) => (key === adSet.key ? next : selected.includes(key)))
                )
              }}
            />
            <span className="wrap-anywhere">{adSet.name}</span>
          </label>
        )
      })}
    </div>
  )
}
