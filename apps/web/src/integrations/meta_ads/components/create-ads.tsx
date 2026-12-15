// apps/web/src/integrations/meta_ads/components/create-ads.tsx

import { useState } from "react"
import { CirclePauseIcon, CirclePlayIcon } from "lucide-react"

import type { EditedValue } from "@/components/tool-ui/edited-values"
import { AdDialog } from "@/integrations/meta_ads/components/ad-dialog"
import { AdEditor } from "@/integrations/meta_ads/components/ad-editor"
import { AdSetPicker } from "@/integrations/meta_ads/components/ad-set-picker"
import { AdsList } from "@/integrations/meta_ads/components/ads-list"
import { CreateAdsSettings } from "@/integrations/meta_ads/components/create-ads-settings"
import { StatusChoice } from "@/integrations/ads/components/status-choice"
import { hasAiGeneratedChange } from "@/integrations/meta_ads/lib/automatic-changes"
import {
  editSetting,
  editStatus,
  setAdSets,
  type EditedAds,
  type SharedKey,
} from "@/integrations/meta_ads/lib/create-ads-edits"
import { MediaAccountContext } from "@/integrations/meta_ads/lib/meta-pictures"
import { MediaUploadOutcome } from "@/integrations/meta_ads/components/media-upload"
import {
  AdOutcomeLinks,
  MetaAdsOutcomeTable,
} from "@/integrations/meta_ads/components/outcome-table"
import { FORMAT_LABELS, type CreateAdsArgs } from "@/integrations/meta_ads/lib/create-ads-args"
import { adRows, statusLines, type AdRow } from "@/integrations/meta_ads/lib/create-ads-checks"
import { REVIEW_LABELS } from "@/integrations/meta_ads/lib/ad-outcome"
import { nextStep, type CreateAdsResult } from "@/integrations/meta_ads/lib/create-ads-result"
import { cn } from "@/lib/utils"

/** The ads to create: one ad edited in place, or a table of them under what they share. */
export function CreateAdsApproval({
  args,
  disabled,
  onEdit,
}: {
  args: CreateAdsArgs
  disabled: boolean
  onEdit: (edits: Record<string, EditedValue>) => void
}) {
  const rows = adRows(args)
  const [openAd, setOpenAd] = useState<number | null>(null)
  const only = rows.length === 1 ? rows[0] : undefined
  const openRow = rows.find((row) => row.ad.index === openAd)
  const delivery = statusLines(args, rows).join(" ")
  const editAds = (ads: EditedAds) => {
    onEdit({ ads })
  }
  const editRow = (row: AdRow) => (key: SharedKey, value: string | null) => {
    const edit = editSetting(args, row.ad.index, key, value)
    onEdit({ [edit.field]: edit.value })
  }
  const adSetPicker = (row: AdRow, fieldId: string) => (
    <AdSetPicker
      args={args}
      disabled={disabled}
      id={fieldId}
      index={row.ad.index}
      onChange={(adSets) => {
        editAds(setAdSets(args, row.ad.index, adSets))
      }}
    />
  )
  const settings = (
    <CreateAdsSettings
      args={args}
      disabled={disabled}
      onEdit={onEdit}
      onEditSetting={editRow}
      renderAdSets={adSetPicker}
      rows={rows}
    />
  )
  return (
    <MediaAccountContext value={args.accountId}>
      <div className="grid min-w-0 gap-5">
        {only ? (
          <>
            <AdEditor
              args={args}
              disabled={disabled}
              onEdit={editAds}
              onEditSetting={editRow(only)}
              row={only}
            />
            {settings}
          </>
        ) : (
          <>
            <div className="grid min-w-0 gap-2">
              <p className="text-sm font-medium">Shared by All Ads</p>
              {settings}
            </div>
            <AdsList args={args} onSelect={setOpenAd} rows={rows} />
          </>
        )}
        <StatusChoice
          activeNote={delivery}
          disabled={disabled}
          lockedNote={
            hasAiGeneratedChange(args.catalogue, args.enabledChanges)
              ? "Paused, because an AI-generated setting is on. Check Meta's preview before activating."
              : null
          }
          onChange={(status) => {
            onEdit(editStatus(args, status))
          }}
          pausedNote={delivery}
          value={rows.some((item) => item.status === "active") ? "active" : "paused"}
        />
        {openRow && !only ? (
          <AdDialog
            args={args}
            disabled={disabled}
            onClose={() => {
              setOpenAd(null)
            }}
            onEdit={editAds}
            onEditSetting={editRow(openRow)}
            onSelect={setOpenAd}
            renderAdSets={adSetPicker}
            row={openRow}
          />
        ) : null}
      </div>
    </MediaAccountContext>
  )
}

/** Says what approving means for delivery, highlighted when anything would start spending. */
export function DeliveryNote({ lines, runs }: { lines: readonly string[]; runs: boolean }) {
  return (
    <div
      className={cn(
        "flex items-start gap-2 text-sm",
        runs
          ? "border-warning/40 bg-warning/10 rounded-lg border px-3 py-2"
          : "text-muted-foreground"
      )}
      role="note"
    >
      {runs ? (
        <CirclePlayIcon aria-hidden="true" className="text-warning-text mt-0.5 size-4 shrink-0" />
      ) : (
        <CirclePauseIcon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
      )}
      <ul className="grid gap-0.5">
        {lines.map((line) => (
          <li key={line} className="wrap-anywhere">
            {line}
          </li>
        ))}
      </ul>
    </div>
  )
}

export function CreateAdsOutcome({ result }: { result: CreateAdsResult }) {
  const step = nextStep(result)
  const rows = result.ads.map((ad, index) => ({
    index,
    name: ad.name,
    adSet: ad.adSetName ?? ad.adSetId,
    format: FORMAT_LABELS[ad.format],
    status: ad.requestedStatus === "active" ? "Active" : "Paused",
    review: ad.outcome === "created" ? REVIEW_LABELS[ad.review] : "",
    links: "",
    outcome: ad.outcome,
    details: [
      ad.message,
      ad.reviewReasons.length > 0 ? `Review: ${ad.reviewReasons.join(" ")}` : null,
    ]
      .filter(Boolean)
      .join(" "),
    errorCode: ad.errorCode,
  }))
  return (
    <div className="grid gap-3">
      {result.createdOffForAi ? (
        <p className="text-sm">
          These ads were created paused because an AI enhancement is on. Preview them on Meta before
          turning them on.
        </p>
      ) : null}
      <MetaAdsOutcomeTable
        columns={[
          { key: "name", kind: "text", label: "Ad" },
          { key: "adSet", kind: "text", label: "Ad Set" },
          { key: "format", kind: "text", label: "Format" },
          { key: "status", kind: "text", label: "Status" },
          { key: "review", kind: "text", label: "Meta Review" },
          { key: "links", kind: "text", label: "Links" },
        ]}
        exportFilename="meta-ads-created-ads.csv"
        renderCell={(column, row) =>
          column.key === "links" ? (
            <AdOutcomeLinks accountId={result.accountId} ad={result.ads[Number(row["index"])]} />
          ) : null
        }
        rows={rows}
      />
      {result.uploads.length > 0 ? (
        <div className="grid gap-2">
          <p className="text-sm font-medium">Uploaded Images</p>
          <MediaUploadOutcome result={{ accountId: result.accountId, uploads: result.uploads }} />
        </div>
      ) : null}
      {step ? <p className="text-sm">{step}</p> : null}
    </div>
  )
}
