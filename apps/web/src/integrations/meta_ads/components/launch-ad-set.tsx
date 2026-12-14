// apps/web/src/integrations/meta_ads/components/launch-ad-set.tsx

import { useId, type ReactNode } from "react"

import type { EditedValue } from "@/components/tool-ui/edited-values"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { SettingRow } from "@/integrations/ads/components/setting-rows"
import { SettingsDialog } from "@/integrations/ads/components/settings-dialog"
import { AdEditor } from "@/integrations/meta_ads/components/ad-editor"
import { AutomaticChanges } from "@/integrations/meta_ads/components/automatic-changes"
import { CreateCampaignApproval } from "@/integrations/meta_ads/components/campaign-summary"
import { UrlTagsRow } from "@/integrations/meta_ads/components/url-tags-row"
import { CreateAdSetApproval } from "@/integrations/meta_ads/components/ad-set-summary"
import { pluralize, urlDomain } from "@/lib/format"
import {
  adSetEdit,
  adsEdit,
  adsIn,
  campaignEdit,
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

/** The campaign and the settings every ad shares, in a modal over the launch card. */
export function LaunchCampaignDialog({
  args,
  disabled,
  fields,
  onClose,
  onEdit,
  urlRow,
}: EditProps & {
  // The approval card's Page, Instagram, link, and button fields.
  fields: ReactNode
  urlRow: AdRow | undefined
}) {
  const id = useId()
  return (
    <SettingsDialog
      eyebrow="Campaign · shared by every ad set"
      onClose={onClose}
      title={args.campaign.name || "Unnamed campaign"}
    >
      <CreateCampaignApproval
        args={args.campaign}
        disabled={disabled}
        embedded
        extraRows={
          <>
            {fields ? (
              <SettingRow
                rowKey="page"
                summary={[args.ads.pageName, urlDomain(args.ads.shared.link)]
                  .filter(Boolean)
                  .join(" · ")}
                title="Page and Link"
              >
                {fields}
              </SettingRow>
            ) : null}
            {urlRow && !urlRow.ad.post ? (
              <UrlTagsRow
                args={args.ads}
                disabled={disabled}
                id={id}
                onEdit={(ads) => {
                  onEdit(adsEdit(ads))
                }}
                onEditSetting={(key, value) => {
                  onEdit(launchSettingEdit(args, urlRow.ad.index, key, value))
                }}
                row={urlRow}
              />
            ) : null}
            <AutomaticChanges
              args={args.ads}
              disabled={disabled}
              onChange={(value) => {
                onEdit({ automatic_changes: value })
              }}
            />
          </>
        }
        onEdit={(edits) => {
          onEdit(campaignEdit(args, edits))
        }}
      />
    </SettingsDialog>
  )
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
  const ads = adsIn(args, adSet.key).length
  return (
    <SettingsDialog
      actions={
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
      eyebrow={`Ad Set · ${String(ads)} ${pluralize(ads, "ad")}`}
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
    </SettingsDialog>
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
    <SettingsDialog eyebrow="Ad" onClose={onClose} title={row.ad.name || "Unnamed ad"}>
      <div className="p-5">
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
      </div>
    </SettingsDialog>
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
