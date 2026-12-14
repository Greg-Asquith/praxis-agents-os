// apps/web/src/integrations/meta_ads/components/ad-set-edits.tsx

import { TriangleAlertIcon } from "lucide-react"
import { useState } from "react"

import type { EditedValue } from "@/components/tool-ui/edited-values"
import { AdSetEditField } from "@/integrations/meta_ads/components/ad-set-edit-field"
import { ChangeBanner } from "@/integrations/ads/components/change-banner"
import {
  MetaAdsLink,
  MetaAdsOutcomeTable,
  type MetaAdsOutcomeRow,
} from "@/integrations/meta_ads/components/outcome-table"
import { SettingRow, SettingRows } from "@/integrations/ads/components/setting-rows"
import { SettingsDialog } from "@/integrations/ads/components/settings-dialog"
import { EditTable } from "@/integrations/meta_ads/components/edit-table"
import {
  adSetEditRows,
  adSetLabels,
  adSetNotes,
  adSetSummary,
  adSetWarnings,
  currentProblems,
  editAdSets,
  editStrategy,
  formatSettingValue,
  settingTitle,
  type AdSetEditArgs,
  type AdSetEditResult,
  type AdSetEditRow,
  type SettingChange,
  type SettingKey,
} from "@/integrations/meta_ads/lib/ad-set-edits"
import { adsManagerObjectUrl } from "@/integrations/meta_ads/lib/ads-manager-link"
import { pluralize } from "@/lib/format"

type Edit = (id: string, change: { included: boolean } | SettingChange) => void

// The settings an ad set can change, as sections in the order they read.
const SECTIONS: { keys: readonly SettingKey[]; title: string }[] = [
  { title: "Name and Dates", keys: ["name", "start_date", "end_date"] },
  {
    title: "Budget and Bidding",
    keys: [
      "bid_strategy",
      "bid_amount",
      "min_roas",
      "min_daily_spend",
      "max_daily_spend",
      "min_lifetime_spend",
      "max_lifetime_spend",
    ],
  },
  {
    title: "Results",
    keys: [
      "goal",
      "pixel",
      "conversion_event",
      "custom_conversion_id",
      "page",
      "app",
      "app_store",
      "attribution",
    ],
  },
  { title: "Delivery", keys: ["frequency_cap", "ad_schedule"] },
  { title: "EU Transparency", keys: ["eu_payer", "eu_beneficiary"] },
]

export function AdSetEditApproval({
  args,
  disabled,
  onFieldEdit,
  proposed,
}: {
  args: AdSetEditArgs
  disabled: boolean
  onFieldEdit: (key: string, value: EditedValue) => void
  proposed: AdSetEditArgs
}) {
  const rows = adSetEditRows(proposed, args)
  const kept = rows.filter((row) => row.included).length
  const edit: Edit = (id, change) => {
    onFieldEdit("changes", editAdSets(rows, id, change))
  }
  const [editing, setEditing] = useState<string | null>(null)
  const open = rows.find((row) => row.edit.id === editing && row.included)
  return (
    <div className="grid min-w-0 gap-3">
      <ChangeBanner detail={`${String(kept)} ${pluralize(kept, "ad set")}`} />
      <EditTable
        ariaLabel="Ad sets to change"
        disabled={disabled}
        noun="Ad Set"
        onCancel={(id) => {
          edit(id, { included: false })
        }}
        onEdit={setEditing}
        onUndo={(id) => {
          edit(id, { included: true })
        }}
        rows={rows.map(({ edit: adSet, included }) => ({
          id: adSet.id,
          included,
          name: adSet.name,
          problem: currentProblems(adSet)[0] ?? null,
          summary: adSetSummary(adSet, editStrategy(adSet)),
        }))}
      />
      {open ? (
        <AdSetDialog
          disabled={disabled}
          edit={edit}
          onClose={() => {
            setEditing(null)
          }}
          row={open}
        />
      ) : null}
    </div>
  )
}

/** One ad set's settings in a modal over the list; edits apply to the draft as they're made. */
function AdSetDialog({
  disabled,
  edit,
  onClose,
  row,
}: {
  disabled: boolean
  edit: Edit
  onClose: () => void
  row: AdSetEditRow
}) {
  const adSet = row.edit
  const problems = currentProblems(adSet)
  const strategy = editStrategy(adSet)
  const labels = adSetLabels(adSet)
  const href = adsManagerObjectUrl("adset", adSet.accountId, adSet.id)
  const sections = SECTIONS.flatMap((section) => {
    const settings = adSet.settings.filter((setting) => section.keys.includes(setting.key))
    return settings.length > 0 ? [{ ...section, settings }] : []
  })
  // A setting no section names still gets edited, under the last one.
  const named = SECTIONS.flatMap((section) => section.keys)
  const other = adSet.settings.filter((setting) => !named.includes(setting.key))
  const last = sections.at(-1)
  if (last) last.settings = [...last.settings, ...other]
  return (
    <SettingsDialog
      actions={href ? <MetaAdsLink href={href}>Open in Ads Manager</MetaAdsLink> : null}
      eyebrow="Ad Set"
      onClose={onClose}
      title={adSet.name}
    >
      <SettingRows
        sections
        ariaLabel={`${adSet.name} settings`}
        bare
        defaultOpen={sections[0]?.title ?? null}
      >
        {sections.map((section) => (
          <SettingRow
            key={section.title}
            rowKey={section.title}
            summary={adSetSummary({ ...adSet, settings: section.settings }, strategy)}
            title={section.title}
          >
            <div className="grid min-w-0 gap-3 sm:grid-cols-2">
              {section.settings.map((setting) => (
                <AdSetEditField
                  key={setting.key}
                  adSet={adSet}
                  disabled={disabled}
                  labels={labels}
                  onChange={(change) => {
                    edit(adSet.id, change)
                  }}
                  setting={setting}
                  strategy={strategy}
                />
              ))}
            </div>
          </SettingRow>
        ))}
      </SettingRows>
      <div className="grid gap-2 border-t p-4 empty:hidden">
        {problems.map((problem) => (
          <p key={problem} className="text-destructive text-sm font-medium">
            {problem}
          </p>
        ))}
        {adSetWarnings(adSet).map((warning) => (
          <p key={warning} className="text-warning-text flex items-start gap-2 text-sm">
            <TriangleAlertIcon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
            {warning}
          </p>
        ))}
        {adSetNotes(adSet).map((note) => (
          <p key={note} className="text-foreground/75 text-sm">
            {note}
          </p>
        ))}
      </div>
    </SettingsDialog>
  )
}

export function AdSetEditOutcome({ result }: { result: AdSetEditResult }) {
  const rows: MetaAdsOutcomeRow[] = result.adSets.flatMap((adSet) => {
    const strategy = adSet.changes.find((change) => change.key === "bid_strategy")?.requested
    return adSet.changes.map((change, index) => ({
      name: adSet.name,
      setting: settingTitle(change.key, strategy ?? null),
      before: formatSettingValue(change.key, change.before, result.currency, adSet.labels),
      after:
        // Nothing was read back, so there is no value to show.
        (adSet.outcome === "failed" || adSet.outcome === "unverified") && change.after === null
          ? "—"
          : formatSettingValue(change.key, change.after, result.currency, adSet.labels),
      outcome: adSet.outcome,
      // The ad set's message once, on its first setting.
      details: index === 0 ? (adSet.message ?? "") : "",
      errorCode: index === 0 ? adSet.errorCode : null,
    }))
  })
  return (
    <MetaAdsOutcomeTable
      columns={[
        { key: "name", kind: "text", label: "Ad Set" },
        { key: "setting", kind: "text", label: "Setting" },
        { key: "before", kind: "text", label: "Before" },
        { key: "after", kind: "text", label: "After" },
      ]}
      exportFilename="meta-ads-ad-set-changes.csv"
      rows={rows}
    />
  )
}
