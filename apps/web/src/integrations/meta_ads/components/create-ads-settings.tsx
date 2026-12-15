// apps/web/src/integrations/meta_ads/components/create-ads-settings.tsx

import { use, useId, useState, type ReactNode } from "react"

import { ApprovalFieldsSlot } from "@/components/tool-ui/approval-fields-slot"
import type { EditedValue } from "@/components/tool-ui/edited-values"
import { fieldOptionLabel } from "@/components/tool-ui/field-options"
import { SettingItem, SettingList } from "@/integrations/ads/components/setting-list"
import { SettingsDialog } from "@/integrations/ads/components/settings-dialog"
import { AutomaticChanges } from "@/integrations/meta_ads/components/automatic-changes"
import { LinkAndButton } from "@/integrations/meta_ads/components/link-and-button"
import { UrlTagsField } from "@/integrations/meta_ads/components/url-tags-field"
import { automaticChangesSummary } from "@/integrations/meta_ads/lib/automatic-changes"
import { adSetName, type CreateAdsArgs } from "@/integrations/meta_ads/lib/create-ads-args"
import {
  checksFor,
  settingsRow,
  type AdCheck,
  type AdRow,
  type CheckField,
} from "@/integrations/meta_ads/lib/create-ads-checks"
import { followsShared, type SharedKey } from "@/integrations/meta_ads/lib/create-ads-edits"

type Setting = "ad_set" | "page" | "link" | "url_tags" | "automatic"

/** The settings every ad shares, or the only ad's own, as rows that each open in a modal. */
export function CreateAdsSettings({
  args,
  disabled,
  onEdit,
  onEditSetting,
  renderAdSets,
  rows,
}: {
  args: CreateAdsArgs
  disabled: boolean
  onEdit: (edits: Record<string, EditedValue>) => void
  onEditSetting: (row: AdRow) => (key: SharedKey, value: string | null) => void
  renderAdSets: (row: AdRow, id: string) => ReactNode
  rows: readonly AdRow[]
}) {
  const id = useId()
  const [setting, setSetting] = useState<Setting | null>(null)
  // The approval card's own Page and Instagram fields, shown under Posting As.
  const pageFields = use(ApprovalFieldsSlot)
  const only = rows.length === 1 ? rows[0] : undefined
  const shared = settingsRow(rows)
  const sharing = rows.filter((row) => followsShared(row.ad))
  const tagsProblem = shared ? (checksFor(shared, "url_tags")[0]?.message ?? null) : null
  // Ads can have different goals, so a shared button has to suit every ad that uses it.
  const linkChecks = uniqueChecks(sharing, "link")
  const buttonChecks = uniqueChecks(sharing, "call_to_action")
  const close = () => {
    setSetting(null)
  }
  const eyebrow = only ? "This ad" : "Shared by all ads"
  return (
    <>
      <SettingList ariaLabel={only ? "Ad settings" : "Settings shared by all ads"}>
        {only ? (
          <SettingItem
            onEdit={() => {
              setSetting("ad_set")
            }}
            summary={only.ad.adSetIds.map((adSetId) => adSetName(args, adSetId)).join(", ")}
            title="Ad Set"
          />
        ) : null}
        {pageFields ? (
          <SettingItem
            onEdit={() => {
              setSetting("page")
            }}
            summary={
              args.instagramName
                ? `${args.pageName} on Facebook and ${args.instagramName} on Instagram.`
                : `${args.pageName} on Facebook. Meta picks the Instagram account for this Page.`
            }
            title="Posting As"
          />
        ) : null}
        {!only && shared ? (
          <SettingItem
            onEdit={() => {
              setSetting("link")
            }}
            problem={[...linkChecks, ...buttonChecks][0]?.message ?? null}
            summary={[shared.link, fieldOptionLabel(shared.callToAction)]
              .filter(Boolean)
              .join(" · ")}
            title="Link and Button"
          />
        ) : null}
        {shared ? (
          <SettingItem
            empty={!shared.urlTags}
            onEdit={() => {
              setSetting("url_tags")
            }}
            problem={tagsProblem}
            summary={shared.urlTags ?? "None"}
            title="URL Tags"
          />
        ) : null}
        <SettingItem
          onEdit={() => {
            setSetting("automatic")
          }}
          summary={automaticChangesSummary(args.catalogue, args.enabledChanges)}
          title="Automatic Changes"
        />
      </SettingList>
      {setting === "page" ? (
        <SettingsDialog eyebrow={eyebrow} onClose={close} size="small" title="Posting As">
          <div className="p-5">{pageFields}</div>
        </SettingsDialog>
      ) : (
        // Kept mounted while the modal is closed, so their checks still hold approval.
        <div hidden>{pageFields}</div>
      )}
      {setting === "ad_set" && only ? (
        <SettingsDialog eyebrow={eyebrow} onClose={close} size="small" title="Ad Set">
          <div className="grid gap-2 p-5">
            <label className="text-sm font-medium" htmlFor={`${id}-adset`}>
              Where the ad is created
            </label>
            {renderAdSets(only, `${id}-adset`)}
          </div>
        </SettingsDialog>
      ) : null}
      {setting === "link" && shared ? (
        <SettingsDialog eyebrow={eyebrow} onClose={close} size="small" title="Link and Button">
          <div className="grid gap-4 p-5">
            <LinkAndButton
              allowedButtons={shared.allowedButtons.filter((button) =>
                sharing.every((row) => row.allowedButtons.includes(button))
              )}
              buttonChecks={buttonChecks}
              callToAction={shared.callToAction}
              disabled={disabled}
              id={id}
              link={shared.link}
              linkChecks={linkChecks}
              onChange={onEditSetting(shared)}
            />
          </div>
        </SettingsDialog>
      ) : null}
      {setting === "url_tags" && shared ? (
        <SettingsDialog eyebrow={eyebrow} onClose={close} size="small" title="URL Tags">
          <div className="p-5">
            <UrlTagsField
              disabled={disabled}
              id={id}
              onChange={(value) => {
                onEditSetting(shared)("url_tags", value)
              }}
              row={shared}
            />
          </div>
        </SettingsDialog>
      ) : null}
      {setting === "automatic" ? (
        <SettingsDialog eyebrow={eyebrow} onClose={close} title="Automatic Changes">
          <div className="p-5">
            <AutomaticChanges
              args={args}
              disabled={disabled}
              onChange={(value) => {
                onEdit({ automatic_changes: value })
              }}
            />
          </div>
        </SettingsDialog>
      ) : null}
    </>
  )
}

// The same problem on many ads is one problem with the value they share.
function uniqueChecks(rows: readonly AdRow[], field: CheckField): AdCheck[] {
  return [
    ...new Map(
      rows.flatMap((row) => checksFor(row, field)).map((check) => [check.message, check])
    ).values(),
  ]
}
