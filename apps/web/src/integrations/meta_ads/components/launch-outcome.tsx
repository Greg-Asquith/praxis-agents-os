// apps/web/src/integrations/meta_ads/components/launch-outcome.tsx

import { CircleAlertIcon, CirclePauseIcon } from "lucide-react"
import { useMemo, useState } from "react"

import { useInstructionAction } from "@/components/tool-ui/conversation-actions-context"
import { Button, buttonVariants } from "@/components/ui/button"
import { DataTable, type DataColumn, type DataRow } from "@/components/ui/data-table"
import { MediaUploadOutcome } from "@/integrations/meta_ads/components/media-upload"
import {
  AdOutcomeLinks,
  MetaAdsLink,
  MetaAdsOutcomeTable,
  type MetaAdsOutcomeRow,
} from "@/integrations/meta_ads/components/outcome-table"
import { REVIEW_LABELS } from "@/integrations/meta_ads/lib/ad-outcome"
import type { OutcomeToken } from "@/integrations/meta_ads/lib/outcomes"
import { adsManagerObjectUrl } from "@/integrations/meta_ads/lib/ads-manager-link"
import { FORMAT_LABELS } from "@/integrations/meta_ads/lib/create-ads-args"
import {
  activateInstruction,
  bannerTone,
  fixAdsInstruction,
  launchNext,
  NOT_SENT,
  refreshInstruction,
  type LaunchResult,
} from "@/integrations/meta_ads/lib/launch-result"
import { pluralize, titleCaseToken } from "@/lib/format"
import { cn } from "@/lib/utils"

const TONES = {
  neutral: { Icon: CirclePauseIcon, className: "" },
  warning: { Icon: CircleAlertIcon, className: "text-warning-text" },
} as const
const AD_SET_COLUMNS: DataColumn[] = [
  { key: "name", kind: "text", label: "Ad Set", width: 220 },
  { key: "built", kind: "text", label: "Ads Built" },
  { key: "switch", kind: "text", label: "In Meta" },
  { key: "review", kind: "text", label: "Meta Review" },
]
const FAILED_COLUMNS: DataColumn[] = [
  { key: "name", kind: "text", label: "Name", width: 200 },
  { key: "parent", kind: "text", label: "Ad Set" },
  { key: "why", kind: "text", label: "Why" },
]

type LaunchAd = LaunchResult["ads"][number]

/** What the launch built, what failed, the safe next step, then its ad sets and every object. */
export function LaunchOutcome({ result }: { result: LaunchResult }) {
  const { Icon, className } = TONES[bannerTone(result.state)]
  const next = launchNext(result)
  const [selected, setSelected] = useState<string | null>(null)
  const campaignHref = result.campaign.id
    ? adsManagerObjectUrl("campaign", result.accountId, result.campaign.id)
    : null
  return (
    <div className="grid min-w-0 gap-3">
      <p className={cn("flex min-w-0 items-start gap-2 text-sm", className)} role="status">
        <Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
        <span className="min-w-0 wrap-anywhere">{result.message}</span>
      </p>
      <p className="text-muted-foreground text-sm">{buildCounts(result)}</p>
      {result.createdOffForAi ? (
        <p className="text-warning-text flex items-start gap-2 text-sm">
          <CircleAlertIcon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <span>
            An AI-generated setting is on, so the ads were created paused. Check Meta&apos;s preview
            before turning them on.
          </span>
        </p>
      ) : null}
      {result.state === "unknown" ? <ConfirmedLines result={result} /> : null}
      <FailedItems result={result} />
      <LaunchActions campaignHref={campaignHref} next={next} result={result} />
      <section aria-label="Ad sets built" className="grid min-w-0 gap-1.5">
        <p className="text-sm font-medium">Ad Sets</p>
        <DataTable
          columns={AD_SET_COLUMNS}
          onRowClick={(row) => {
            const key = String(row["key"])
            setSelected(key === selected ? null : key)
          }}
          pageSize={25}
          renderCell={(column, row) =>
            column.key === "built" && row["short"] === "yes" ? (
              <span className="text-warning-text font-medium">{String(row["built"])}</span>
            ) : null
          }
          rowClassName={(row) =>
            row["key"] === selected
              ? "bg-muted/70 shadow-[inset_3px_0_0_var(--primary)]"
              : undefined
          }
          rowDetails={false}
          rowNoun={["ad set", "ad sets"]}
          rows={adSetRows(result)}
          searchable={result.adSets.length >= 10}
        />
      </section>
      <details className="min-w-0">
        <summary className="text-muted-foreground cursor-pointer text-sm select-none">
          {selected ? "Everything Built in This Ad Set" : "Everything Built"}
        </summary>
        <div className="mt-2">
          <ObjectsTable adSetKey={selected} result={result} />
        </div>
      </details>
      {result.uploads.length > 0 ? (
        <details className="min-w-0">
          <summary className="text-muted-foreground cursor-pointer text-sm select-none">
            Uploaded Images
          </summary>
          <div className="mt-2">
            <MediaUploadOutcome result={{ accountId: result.accountId, uploads: result.uploads }} />
          </div>
        </details>
      ) : null}
      <p className="text-muted-foreground text-xs">
        “In Meta” is the switch Meta shows after the build, read back, not what was asked for.
      </p>
    </div>
  )
}

/** Refresh, fix, or review a start, each only when it's safe; Ads Manager is always offered. */
function LaunchActions({
  campaignHref,
  next,
  result,
}: {
  campaignHref: string | null
  next: ReturnType<typeof launchNext>
  result: LaunchResult
}) {
  const { available, error, send, sending } = useInstructionAction()
  const ask = (text: string) => {
    void send(text)
  }
  const fixCount = next.fixAds.length
  return (
    <div className="grid min-w-0 gap-1.5">
      <div className="flex flex-wrap items-center gap-2">
        {next.refresh ? (
          <Button
            disabled={!available || sending}
            onClick={() => {
              ask(refreshInstruction(result))
            }}
            type="button"
          >
            Refresh Status
          </Button>
        ) : null}
        {fixCount > 0 ? (
          <Button
            disabled={!available || sending}
            onClick={() => {
              ask(fixAdsInstruction(result, next.fixAds))
            }}
            type="button"
          >
            Fix {String(fixCount)} Failed {pluralize(fixCount, "Ad")}…
          </Button>
        ) : null}
        {campaignHref ? (
          <a
            className={buttonVariants({ variant: "outline" })}
            href={campaignHref}
            rel="noreferrer"
            target="_blank"
          >
            Open in Ads Manager
          </a>
        ) : null}
        {next.activate ? (
          <Button
            disabled={!available || sending}
            onClick={() => {
              ask(activateInstruction(result))
            }}
            type="button"
            variant="outline"
          >
            Review Activation…
          </Button>
        ) : null}
      </div>
      {next.refresh ? (
        <p className="text-muted-foreground text-xs">
          Refresh only reads from Meta. It never creates or turns on anything.
        </p>
      ) : null}
      {fixCount > 0 ? (
        <p className="text-muted-foreground text-xs">
          Fixing sends only {fixCount === 1 ? "this ad" : "these ads"}, into the ad sets that
          already exist, after you approve. Don&apos;t launch it again, as that would make a second
          campaign.
        </p>
      ) : null}
      {next.activate ? (
        <p className="text-muted-foreground text-xs">
          Turning it on needs its own approval. You can leave it paused.
        </p>
      ) : null}
      {error ? <p className="text-destructive text-sm">{error}</p> : null}
    </div>
  )
}

/** What Meta confirmed paused and what it didn't, as plain lines, after a lost reply. */
function ConfirmedLines({ result }: { result: LaunchResult }) {
  const objects = [result.campaign, ...result.adSets, ...result.ads]
  const confirmed = objects.filter((item) => item.outcome === "created" && item.status === "PAUSED")
  const unconfirmed = objects.filter(
    (item) =>
      item.outcome === "unverified" || (item.outcome === "created" && item.status !== "PAUSED")
  )
  return (
    <dl className="grid gap-1 text-sm">
      <div className="flex min-w-0 flex-wrap gap-x-2">
        <dt className="text-muted-foreground">Confirmed Paused</dt>
        <dd className="min-w-0 wrap-anywhere">{names(confirmed) || "Nothing yet"}</dd>
      </div>
      <div className="flex min-w-0 flex-wrap gap-x-2">
        <dt className="text-warning-text">Not Confirmed</dt>
        <dd className="min-w-0 wrap-anywhere">{names(unconfirmed) || "Nothing"}</dd>
      </div>
    </dl>
  )
}

function names(items: readonly { name: string }[]): string {
  const shown = items.slice(0, 5).map((item) => item.name)
  const more = items.length - shown.length
  return more > 0 ? `${shown.join(", ")} and ${String(more)} more` : shown.join(", ")
}

/** The ad sets and ads Meta didn't build, with why, above everything that worked. */
function FailedItems({ result }: { result: LaunchResult }) {
  const rows = useMemo(() => failedRows(result), [result])
  if (rows.length === 0) return null
  return (
    <section
      aria-label="Not built"
      className="border-warning/40 bg-warning/10 grid min-w-0 gap-2 rounded-lg border px-3 py-2.5"
    >
      <p className="text-warning-text text-sm font-medium">
        {String(rows.length)} {pluralize(rows.length, "item")} weren&apos;t built
      </p>
      <DataTable
        columns={FAILED_COLUMNS}
        pageSize={10}
        renderCell={(column, row) =>
          column.key === "why" ? (
            <span className="block text-sm wrap-anywhere whitespace-normal">
              {String(row["why"])}
            </span>
          ) : null
        }
        rowDetails={false}
        rowNoun={["item", "items"]}
        rows={rows}
      />
    </section>
  )
}

function failedRows(result: LaunchResult): DataRow[] {
  const adSetNames = new Map(result.adSets.map((adSet) => [adSet.key, adSet.name]))
  const rows: DataRow[] = []
  if (result.campaign.outcome === "failed")
    rows.push({ name: result.campaign.name, parent: "", why: result.campaign.message ?? "" })
  for (const adSet of result.adSets) {
    if (adSet.outcome === "failed")
      rows.push({ name: adSet.name, parent: "", why: adSet.message ?? "" })
  }
  for (const ad of result.ads) {
    if (ad.outcome !== "failed" || !ad.adSetCreated) continue
    rows.push({
      name: ad.name,
      parent: adSetNames.get(ad.adSetKey) ?? "",
      why:
        ad.errorCode && NOT_SENT.has(ad.errorCode)
          ? "Not sent: the build stopped."
          : (ad.message ?? ""),
    })
  }
  return rows
}

function adSetRows(result: LaunchResult): DataRow[] {
  return result.adSets
    .map((adSet) => {
      const ads = result.ads.filter((ad) => ad.adSetKey === adSet.key)
      const built = ads.filter((ad) => ad.outcome === "created")
      const reviews = new Map<string, number>()
      for (const ad of built) {
        const label = REVIEW_LABELS[ad.review]
        reviews.set(label, (reviews.get(label) ?? 0) + 1)
      }
      return {
        key: adSet.key,
        name: adSet.name,
        built: `${String(built.length)} of ${String(ads.length)}`,
        short: built.length < ads.length ? "yes" : "no",
        switch: switchLabel(adSet.outcome, adSet.status),
        review: [...reviews].map(([label, count]) => `${String(count)} ${label}`).join(", "),
      }
    })
    .sort((left, right) => (left.short === right.short ? 0 : left.short === "yes" ? -1 : 1))
}

/** The campaign, then each ad set followed by its ads, or one ad set's when one is chosen. */
function ObjectsTable({ adSetKey, result }: { adSetKey: string | null; result: LaunchResult }) {
  return (
    <MetaAdsOutcomeTable
      columns={[
        { key: "name", kind: "text", label: "Name" },
        { key: "type", kind: "text", label: "Type" },
        { key: "switch", kind: "text", label: "In Meta" },
        { key: "review", kind: "text", label: "Meta Review" },
        { key: "links", kind: "text", label: "Links" },
      ]}
      exportFilename="meta-ads-launch.csv"
      renderCell={(column, row) => {
        if (column.key === "name") {
          return (
            <span className={cn("wrap-anywhere", row["level"] === "ad" && "pl-4")}>
              {String(row["name"])}
            </span>
          )
        }
        if (column.key !== "links") return null
        const ad: LaunchAd | undefined = result.ads[Number(row["adIndex"])]
        if (row["level"] === "ad") {
          return ad?.adSetCreated ? <AdOutcomeLinks accountId={result.accountId} ad={ad} /> : null
        }
        const href =
          typeof row["id"] === "string" && (row["level"] === "campaign" || row["level"] === "adset")
            ? adsManagerObjectUrl(row["level"], result.accountId, row["id"])
            : null
        return href ? <MetaAdsLink href={href}>Open in Ads Manager</MetaAdsLink> : null
      }}
      rows={launchRows(result, adSetKey)}
    />
  )
}

function launchRows(result: LaunchResult, adSetKey: string | null): MetaAdsOutcomeRow[] {
  const { campaign } = result
  const rows: MetaAdsOutcomeRow[] = adSetKey
    ? []
    : [
        {
          level: "campaign",
          name: campaign.name,
          type: "Campaign",
          id: campaign.id,
          switch: switchLabel(campaign.outcome, campaign.status),
          review: "",
          outcome: shownOutcome(campaign.outcome, campaign.errorCode),
          details: campaign.message ?? "",
          errorCode: campaign.errorCode,
        },
      ]
  for (const adSet of result.adSets) {
    if (adSetKey && adSet.key !== adSetKey) continue
    rows.push({
      level: "adset",
      name: adSet.name,
      type: "Ad Set",
      id: adSet.id,
      switch: switchLabel(adSet.outcome, adSet.status),
      review: "",
      outcome: shownOutcome(adSet.outcome, adSet.errorCode),
      details: adSet.message ?? "",
      errorCode: adSet.errorCode,
    })
    result.ads.forEach((ad, adIndex) => {
      if (ad.adSetKey !== adSet.key) return
      rows.push({
        level: "ad",
        adIndex,
        name: ad.name,
        type: `${FORMAT_LABELS[ad.format]} Ad`,
        id: ad.adId,
        switch: switchLabel(ad.outcome, ad.status),
        review: ad.outcome === "created" ? REVIEW_LABELS[ad.review] : "",
        outcome: shownOutcome(ad.outcome, ad.errorCode),
        details: [
          ad.adSetCreated ? null : "Skipped: its ad set wasn't created.",
          ad.message,
          ad.reviewReasons.length > 0 ? `Review: ${ad.reviewReasons.join(" ")}` : null,
        ]
          .filter(Boolean)
          .join(" "),
        errorCode: ad.errorCode,
      })
    })
  }
  return rows
}

function shownOutcome(outcome: OutcomeToken, errorCode: string | null): OutcomeToken {
  return outcome === "failed" && errorCode && NOT_SENT.has(errorCode) ? "skipped" : outcome
}

/** The switch Meta read back, never the one requested; an unread object isn't called paused. */
function switchLabel(outcome: string, status: string | null): string {
  if (outcome === "unverified") return "Not Confirmed"
  if (outcome !== "created") return ""
  if (status === "ACTIVE") return "On"
  return status ? titleCaseToken(status.toLowerCase(), "Not Confirmed") : "Not Confirmed"
}

/** What Meta built, as counts, so a launch of 50 ads reads in one line before the tables. */
function buildCounts(result: LaunchResult): string {
  const created = (items: { outcome: string }[]) =>
    items.filter((item) => item.outcome === "created").length
  const reviewing = result.ads.filter(
    (ad) => ad.outcome === "created" && ad.review === "in_review"
  ).length
  const uploaded = result.uploads.filter((upload) => upload.outcome === "uploaded").length
  const parts = [
    `${String(created([result.campaign]))} of 1 campaign`,
    `${String(created(result.adSets))} of ${String(result.adSets.length)} ad sets`,
    `${String(created(result.ads))} of ${String(result.ads.length)} ads built`,
    uploaded > 0 ? `${String(uploaded)} ${pluralize(uploaded, "image")} uploaded` : null,
    reviewing > 0 ? `${String(reviewing)} waiting for Meta's review` : null,
  ]
  return parts.filter(Boolean).join(" · ")
}
