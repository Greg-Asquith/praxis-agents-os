// apps/web/src/integrations/meta_ads/components/ad-edits.tsx

import { useState } from "react"

import type { EditedValue } from "@/components/tool-ui/edited-values"
import { AdCreativeEdit } from "@/integrations/meta_ads/components/ad-creative-edit"
import { TextField } from "@/integrations/ads/components/controls"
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
  adEditRows,
  adEditSummary,
  adEditTimeZone,
  adNote,
  adSetScheduleText,
  adSettingProblem,
  adSettingTitle,
  creativeOutcomeSetting,
  creativeOutcomeText,
  currentAdProblems,
  editAds,
  formatAdSetting,
  type AdEdit,
  type AdEditArgs,
  type AdEditResult,
  type AdEditRow,
  type AdSettingEdit,
} from "@/integrations/meta_ads/lib/ad-edits"
import { adsManagerObjectUrl } from "@/integrations/meta_ads/lib/ads-manager-link"
import { pluralize } from "@/lib/format"
import { cn } from "@/lib/utils"

type Edit = (id: string, change: Parameters<typeof editAds>[2]) => void

export function AdEditApproval({
  args,
  disabled,
  onFieldEdit,
  proposed,
}: {
  args: AdEditArgs
  disabled: boolean
  onFieldEdit: (key: string, value: EditedValue) => void
  proposed: AdEditArgs
}) {
  const rows = adEditRows(proposed, args)
  const kept = rows.filter((row) => row.included).length
  const timeZone = adEditTimeZone(proposed)
  const edit: Edit = (id, change) => {
    onFieldEdit("changes", editAds(rows, id, change))
  }
  const [editing, setEditing] = useState<string | null>(null)
  const open = rows.find((row) => row.edit.id === editing && row.included)
  return (
    <div className="grid min-w-0 gap-3">
      <ChangeBanner
        detail={`${String(kept)} ${pluralize(kept, "ad")}${timeZone ? ` · Times in ${timeZone}` : ""}`}
      />
      <EditTable
        ariaLabel="Ads to change"
        disabled={disabled}
        noun="Ad"
        onCancel={(id) => {
          edit(id, { included: false })
        }}
        onEdit={setEditing}
        onUndo={(id) => {
          edit(id, { included: true })
        }}
        rows={rows.map(({ edit: ad, included }) => ({
          id: ad.id,
          included,
          name: ad.name,
          problem: currentAdProblems(ad)[0] ?? null,
          summary: adEditSummary(ad),
        }))}
      />
      {open ? (
        <AdDialog
          catalogue={args.catalogue}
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

/** One ad's times and creative in a modal over the list; edits apply to the draft as they're made. */
function AdDialog({
  catalogue,
  disabled,
  edit,
  onClose,
  row,
}: {
  catalogue: unknown
  disabled: boolean
  edit: Edit
  onClose: () => void
  row: AdEditRow
}) {
  const ad = row.edit
  const problems = currentAdProblems(ad)
  const note = adNote(ad)
  const href = adsManagerObjectUrl("ad", ad.accountId, ad.id)
  const schedules = ad.settings.some((setting) => setting.key !== "name")
  const adSetRuns = schedules ? adSetScheduleText(ad) : null
  return (
    <SettingsDialog
      actions={href ? <MetaAdsLink href={href}>Open in Ads Manager</MetaAdsLink> : null}
      eyebrow="Ad"
      onClose={onClose}
      title={ad.name}
    >
      <SettingRows
        sections
        ariaLabel={`${ad.name} settings`}
        bare
        defaultOpen={ad.settings.length > 0 ? "times" : "creative"}
      >
        {ad.settings.length > 0 ? (
          <SettingRow
            rowKey="times"
            summary={adEditSummary({ ...ad, creative: null })}
            title="Name and Times"
          >
            <div className="grid min-w-0 gap-3 sm:grid-cols-2">
              {ad.settings.map((setting) => (
                <AdEditField
                  key={setting.key}
                  ad={ad}
                  disabled={disabled}
                  onChange={(value) => {
                    edit(ad.id, { key: setting.key, value })
                  }}
                  setting={setting}
                />
              ))}
              {adSetRuns ? (
                <div className="grid min-w-0 content-start gap-1">
                  <p className="text-sm font-medium">Ad Set Runs</p>
                  <p className="text-foreground/80 flex min-h-9 items-center text-sm">
                    {adSetRuns}
                  </p>
                  <p className="text-muted-foreground text-sm">
                    The ad's times must fall inside this.
                  </p>
                </div>
              ) : null}
            </div>
            {schedules ? (
              <p className="text-muted-foreground text-sm">
                Leave a time empty and the ad follows its ad set's schedule.
              </p>
            ) : null}
          </SettingRow>
        ) : null}
        {ad.creative ? (
          <SettingRow
            rowKey="creative"
            summary={adEditSummary({ ...ad, settings: [] })}
            title="Creative"
          >
            <AdCreativeEdit
              ad={ad}
              catalogue={catalogue}
              disabled={disabled}
              onChange={(creative, name) => {
                edit(ad.id, { creative, name })
              }}
            />
          </SettingRow>
        ) : null}
      </SettingRows>
      <div className="grid gap-2 border-t p-4 empty:hidden">
        {problems.map((problem) => (
          <p key={problem} className="text-destructive text-sm font-medium">
            {problem}
          </p>
        ))}
        {note ? <p className="text-foreground/75 text-sm">{note}</p> : null}
      </div>
    </SettingsDialog>
  )
}

/** One setting's new value, with its value now and any problem with the new one. */
function AdEditField({
  ad,
  disabled,
  onChange,
  setting,
}: {
  ad: AdEdit
  disabled: boolean
  onChange: (value: string) => void
  setting: AdSettingEdit
}) {
  const title = adSettingTitle(setting.key)
  const before = ad.check?.before[setting.key] ?? null
  const problem = adSettingProblem(setting)
  const name = setting.key === "name"
  return (
    <div className={cn("grid min-w-0 content-start gap-1", name && "sm:col-span-2")}>
      {name ? (
        <TextField
          disabled={disabled}
          invalid={problem !== null}
          label={title}
          onChange={onChange}
          value={setting.value}
        />
      ) : (
        // As End Date on Edit Ad Sets: an empty field clears the ad's own time.
        <TextField
          disabled={disabled}
          invalid={problem !== null}
          label={`${title} (Optional)`}
          onChange={(value) => {
            onChange(value || "none")
          }}
          type="datetime-local"
          value={setting.value === "none" ? "" : setting.value}
        />
      )}
      <p className="text-muted-foreground text-sm">
        Current Setting: {formatAdSetting(setting.key, before)}
      </p>
      {problem ? <p className="text-destructive text-sm">{problem}</p> : null}
    </div>
  )
}

export function AdEditOutcome({ result }: { result: AdEditResult }) {
  const rows: MetaAdsOutcomeRow[] = result.ads.flatMap((ad) => [
    ...ad.changes.map((change, index) => ({
      name: ad.name,
      setting: adSettingTitle(change.key),
      before: formatAdSetting(change.key, change.before),
      after:
        // Nothing was read back, so there is no value to show.
        (ad.outcome === "failed" || ad.outcome === "unverified") && change.after === null
          ? "—"
          : formatAdSetting(change.key, change.after),
      outcome: ad.outcome,
      // The ad's message once, on its first setting.
      details: index === 0 ? (ad.message ?? "") : "",
      errorCode: index === 0 ? ad.errorCode : null,
    })),
    ...(ad.creative
      ? [
          {
            name: ad.name,
            setting: creativeOutcomeSetting(ad.creative),
            before: "Previous version",
            after: creativeOutcomeText(ad.creative),
            outcome: ad.outcome,
            details: ad.changes.length === 0 ? (ad.message ?? "") : "",
            errorCode: ad.changes.length === 0 ? ad.errorCode : null,
          },
        ]
      : []),
  ])
  return (
    <MetaAdsOutcomeTable
      columns={[
        { key: "name", kind: "text", label: "Ad" },
        { key: "setting", kind: "text", label: "Setting" },
        { key: "before", kind: "text", label: "Before" },
        { key: "after", kind: "text", label: "After" },
      ]}
      exportFilename="meta-ads-ad-changes.csv"
      rows={rows}
    />
  )
}
