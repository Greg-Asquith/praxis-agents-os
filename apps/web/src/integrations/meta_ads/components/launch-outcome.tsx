// apps/web/src/integrations/meta_ads/components/launch-outcome.tsx

import { CircleAlertIcon, CirclePauseIcon } from "lucide-react"
import { useMemo, useState } from "react"

import { useInstructionAction } from "@/components/tool-ui/conversation-actions-context"
import { Button, buttonVariants } from "@/components/ui/button"
import { DataTable, type DataColumn } from "@/components/ui/data-table"
import { MediaUploadOutcome } from "@/integrations/meta_ads/components/media-upload"
import {
  AdOutcomeLinks,
  MetaAdsLink,
  MetaAdsOutcomeTable,
} from "@/integrations/meta_ads/components/outcome-table"
import { adsManagerObjectUrl } from "@/integrations/meta_ads/lib/ads-manager-link"
import {
  activateInstruction,
  fixAdsInstruction,
  launchNext,
  refreshInstruction,
  type LaunchNext,
  type LaunchResult,
} from "@/integrations/meta_ads/lib/launch-result"
import {
  adSetRows,
  buildCounts,
  failedRows,
  launchRows,
} from "@/integrations/meta_ads/lib/launch-rows"
import { pluralize } from "@/lib/format"
import { cn } from "@/lib/utils"
import { SELECTED_ROW_CLASS } from "@/integrations/ads/lib/selected-row"

// Below this many ad sets the table's search only adds noise.
const SEARCH_FROM = 10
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
  const { Icon, className } = TONES[result.state === "paused" ? "neutral" : "warning"]
  const next = launchNext(result)
  const [selected, setSelected] = useState<string | null>(null)
  const [showObjects, setShowObjects] = useState(false)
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
            // The chosen ad set's objects are in the folded table, so it opens with the choice.
            if (key !== selected) setShowObjects(true)
          }}
          pageSize={25}
          renderCell={(column, row) =>
            column.key === "built" && row["short"] === "yes" ? (
              <span className="text-warning-text font-medium">{String(row["built"])}</span>
            ) : null
          }
          rowClassName={(row) => (row["key"] === selected ? SELECTED_ROW_CLASS : undefined)}
          rowDetails={false}
          rowNoun={["ad set", "ad sets"]}
          rows={adSetRows(result)}
          searchable={result.adSets.length >= SEARCH_FROM}
        />
      </section>
      <details
        className="min-w-0"
        onToggle={(event) => {
          setShowObjects(event.currentTarget.open)
        }}
        open={showObjects}
      >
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
  next: LaunchNext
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

/** What Meta confirmed paused, what it didn't, and what it shows with other settings. */
function ConfirmedLines({ result }: { result: LaunchResult }) {
  const paused = (item: { outcome: string; status: string | null }) =>
    item.outcome === "created" && item.status === "PAUSED"
  // Read back paused, but Meta shows a setting or automatic change other than approved.
  const parents = [result.campaign, ...result.adSets]
  const changedAd = (ad: LaunchAd) => ad.unexpectedChanges.length > 0
  const differing = [
    ...parents.filter((item) => paused(item) && !item.verified),
    ...result.ads.filter((ad) => paused(ad) && changedAd(ad)),
  ]
  const objects = [...parents, ...result.ads]
  const confirmed = [
    ...parents.filter((item) => paused(item) && item.verified),
    ...result.ads.filter((ad) => paused(ad) && !changedAd(ad)),
  ]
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
      {differing.map((item, index) => (
        <div key={`${String(index)}:${item.name}`} className="flex min-w-0 flex-wrap gap-x-2">
          <dt className="text-warning-text wrap-anywhere">{item.name}</dt>
          <dd className="min-w-0 wrap-anywhere">
            {item.message ?? "Meta shows other settings than approved."}
          </dd>
        </div>
      ))}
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
  const skipped = result.ads.filter((ad) => ad.outcome === "failed" && !ad.adSetCreated).length
  return (
    <section
      aria-label="Not built"
      className="border-warning/40 bg-warning/10 grid min-w-0 gap-2 rounded-lg border px-3 py-2.5"
    >
      <p className="text-warning-text text-sm font-medium">
        {String(rows.length)} {pluralize(rows.length, "item")}{" "}
        {rows.length === 1 ? "wasn't" : "weren't"} built
        {skipped > 0
          ? `, so ${String(skipped)} ${pluralize(skipped, "ad")} in ${skipped === 1 ? "it" : "them"} ${skipped === 1 ? "wasn't" : "weren't"} sent`
          : ""}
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
