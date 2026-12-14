// apps/web/src/integrations/meta_ads/lib/launch-result.ts

import { AD_FORMATS, type AdFormat } from "@/integrations/meta_ads/lib/automatic-changes"
import { parseAdOutcomeFields, type AdOutcomeFields } from "@/integrations/meta_ads/lib/ad-outcome"
import {
  parseMediaUploadResult,
  type MediaUploadResult,
} from "@/integrations/meta_ads/lib/media-upload"
import { isNonEmptyString, isOneOf, isRecord, stringValue } from "@/lib/guards"

// Unknown: a create or read wasn't confirmed. On: Meta shows a switch on that was sent paused.
type LaunchState = "paused" | "partial" | "unknown" | "on"
type BuildOutcome = "created" | "failed" | "unverified"

const STATES: ReadonlySet<LaunchState> = new Set(["paused", "partial", "unknown", "on"])
const OUTCOMES: ReadonlySet<BuildOutcome> = new Set(["created", "failed", "unverified"])

type LaunchObject = {
  name: string
  outcome: BuildOutcome
  id: string | null
  message: string | null
  errorCode: string | null
  // The switch Meta shows, such as PAUSED; null when it wasn't created or read back.
  status: string | null
}

type LaunchAdSetResult = LaunchObject & { key: string }
type LaunchAdResult = AdOutcomeFields & {
  outcome: BuildOutcome
  format: AdFormat
  adSetKey: string
  // False when the ad's ad set was never created, so the ad was skipped.
  adSetCreated: boolean
  status: string | null
}

export type LaunchResult = {
  accountId: string
  state: LaunchState
  message: string
  campaign: LaunchObject
  adSets: LaunchAdSetResult[]
  ads: LaunchAdResult[]
  uploads: MediaUploadResult["uploads"]
  createdOffForAi: boolean
}

export function parseLaunchResult(value: unknown): LaunchResult | null {
  if (
    !isRecord(value) ||
    !isNonEmptyString(value["account_id"]) ||
    !isOneOf(STATES, value["state"]) ||
    typeof value["message"] !== "string" ||
    !Array.isArray(value["ad_sets"]) ||
    !Array.isArray(value["ads"])
  )
    return null
  const campaign = parseObject(value["campaign"], "campaign_id")
  const uploads = parseMediaUploadResult({
    account_id: value["account_id"],
    uploads: value["uploads"],
  })
  if (!campaign || !uploads) return null
  const adSets: LaunchAdSetResult[] = []
  for (const item of value["ad_sets"]) {
    const adSet = parseObject(item, "adset_id")
    if (!isRecord(item) || !adSet || !isNonEmptyString(item["key"])) return null
    adSets.push({ ...adSet, key: item["key"] })
  }
  const ads: LaunchAdResult[] = []
  for (const item of value["ads"]) {
    const ad = parseAd(item)
    if (!ad) return null
    ads.push(ad)
  }
  return {
    accountId: value["account_id"],
    state: value["state"],
    message: value["message"],
    campaign,
    adSets,
    ads,
    uploads: uploads.uploads,
    createdOffForAi: value["created_off_for_ai"] === true,
  }
}

function parseObject(value: unknown, idKey: string): LaunchObject | null {
  if (!isRecord(value) || !isNonEmptyString(value["name"]) || !isOneOf(OUTCOMES, value["outcome"]))
    return null
  return {
    name: value["name"],
    outcome: value["outcome"],
    id: stringValue(value[idKey]),
    message: stringValue(value["message"]),
    errorCode: stringValue(value["error_code"]),
    status: stringValue(value["status"]),
  }
}

function parseAd(value: unknown): LaunchAdResult | null {
  if (!isRecord(value) || !isNonEmptyString(value["ad_set_key"])) return null
  // An ad whose ad set was never created has no ad set ID.
  const adSetCreated = isNonEmptyString(value["adset_id"])
  const fields = parseAdOutcomeFields({
    ...value,
    adset_id: adSetCreated ? value["adset_id"] : value["ad_set_key"],
  })
  const { format, outcome } = value
  if (!fields || !isOneOf(AD_FORMATS, format) || !isOneOf(OUTCOMES, outcome)) return null
  return {
    ...fields,
    format,
    outcome,
    adSetKey: value["ad_set_key"],
    adSetCreated,
    status: stringValue(value["status"]),
  }
}

// Codes for an object the build never sent, because its parent wasn't created or the build stopped.
export const NOT_SENT = new Set(["CAMPAIGN_NOT_CREATED", "AD_SET_NOT_CREATED", "NOT_DISPATCHED"])

type LaunchNext = {
  // A read is the only safe step while anything is unconfirmed or Meta shows a switch on.
  refresh: boolean
  // Ads that can go into their already-built ad set, once nothing is unconfirmed.
  fixAds: LaunchAdResult[]
  // Every object built and read back paused with no ad rejected, so a start can be reviewed.
  activate: boolean
}

/** Which follow-up the card offers; each only when the evidence makes it safe. */
export function launchNext(result: LaunchResult): LaunchNext {
  const objects = [result.campaign, ...result.adSets, ...result.ads]
  const unconfirmed =
    result.state === "unknown" || objects.some((item) => item.outcome === "unverified")
  const fixAds =
    !unconfirmed && result.state === "partial" && result.campaign.outcome === "created"
      ? result.ads.filter((ad) => ad.outcome === "failed" && ad.adSetCreated)
      : []
  return {
    refresh: unconfirmed || result.state === "on",
    fixAds,
    activate:
      result.state === "paused" &&
      objects.every((item) => item.outcome === "created" && item.status === "PAUSED") &&
      result.ads.every((ad) => ad.review !== "rejected"),
  }
}

/** Asks the agent for a read-only check of what the launch built. */
export function refreshInstruction(result: LaunchResult): string {
  const { campaign } = result
  const which = campaign.id ? `${campaign.name} (campaign ${campaign.id})` : campaign.name
  return `Read ${which} again in Meta Ads account ${result.accountId} with meta_ads_list_objects, with its ad sets and ads, and tell me what exists and what is on. Only read: don't create, retry, or turn on anything.`
}

/** Asks the agent to create only the failed ads, into the ad sets the launch already built. */
export function fixAdsInstruction(result: LaunchResult, ads: readonly LaunchAdResult[]): string {
  const items = ads.map((ad) => `"${ad.name}" in ad set ${ad.adSetId}`).join(", ")
  return `In ${result.campaign.name}, create only the ads that weren't built: ${items}. Use meta_ads_create_ads into those existing ad sets, paused, with the launch's design for each ad and a fix for why it failed, for my approval. Don't launch the campaign again.`
}

/** Asks the agent for the separate approval that turns the paused build on. */
export function activateInstruction(result: LaunchResult): string {
  return `Read ${result.campaign.name} (campaign ${result.campaign.id ?? ""}) again, then propose turning it on with its ad sets and ads using meta_ads_update_status, for my separate approval.`
}

/** What to say first, from the state the build ended in. */
export function bannerTone(state: LaunchState): "neutral" | "warning" {
  return state === "paused" ? "neutral" : "warning"
}
