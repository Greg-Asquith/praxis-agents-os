// apps/web/src/integrations/meta_ads/lib/launch-rows.ts

import type { DataRow } from "@/components/ui/data-table"
import type { MetaAdsOutcomeRow } from "@/integrations/meta_ads/components/outcome-table"
import { REVIEW_LABELS } from "@/integrations/meta_ads/lib/ad-outcome"
import { FORMAT_LABELS } from "@/integrations/meta_ads/lib/create-ads-args"
import type { BuildOutcome, LaunchResult } from "@/integrations/meta_ads/lib/launch-result"
import type { OutcomeToken } from "@/integrations/meta_ads/lib/outcomes"
import { pluralize, titleCaseToken } from "@/lib/format"

// Codes for an object the build never sent, because its parent wasn't created or the build stopped.
const NOT_SENT = new Set(["CAMPAIGN_NOT_CREATED", "AD_SET_NOT_CREATED", "NOT_DISPATCHED"])

/** The campaign, ad sets, and ads Meta didn't build, with why; ads skipped with a parent are left out. */
export function failedRows(result: LaunchResult): DataRow[] {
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

/** One row per ad set with how many of its ads were built, short ones first. */
export function adSetRows(result: LaunchResult): DataRow[] {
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
export function launchRows(result: LaunchResult, adSetKey: string | null): MetaAdsOutcomeRow[] {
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
function switchLabel(outcome: BuildOutcome, status: string | null): string {
  if (outcome === "unverified") return "Not Confirmed"
  if (outcome !== "created") return ""
  if (status === "ACTIVE") return "On"
  return status ? titleCaseToken(status.toLowerCase(), "Not Confirmed") : "Not Confirmed"
}

/** What Meta built, as counts, so a launch of 50 ads reads in one line before the tables. */
export function buildCounts(result: LaunchResult): string {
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
