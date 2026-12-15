// apps/web/src/integrations/meta_ads/lib/object-details.ts

import { fieldOptionLabel } from "@/components/tool-ui/field-options"
import { nodeText } from "@/components/tool-ui/untrusted-node"
import {
  formatAdSchedule,
  formatAttribution,
  formatFrequencyCap,
  parseAdSchedule,
  parseAttribution,
  parseFrequencyCap,
} from "@/integrations/meta_ads/lib/ad-set-delivery"
import {
  META_ADS_OBJECT_TYPES,
  type MetaAdsObjectType,
} from "@/integrations/meta_ads/lib/ads-manager-link"
import {
  parsePost,
  previewMedia,
  type PreviewMedia,
} from "@/integrations/meta_ads/lib/create-ads-args"
import {
  isCurrency,
  isMetaAdsObject,
  type MetaAdsObject,
} from "@/integrations/meta_ads/lib/read-models"
import {
  detailedGroups,
  itemName,
  targetingItems,
} from "@/integrations/meta_ads/lib/targeting-edit"
import {
  audiencesText,
  peopleText,
  placesText,
  whereText,
} from "@/integrations/meta_ads/lib/targeting-edits"
import { placeName, targetingSentences } from "@/integrations/meta_ads/lib/targeting-sentence"
import { formatCurrencyAmount, formatDateTime, humanizeKey, titleCaseToken } from "@/lib/format"
import { isOneOf, isRecord, isStringArray, stringList, stringValue } from "@/lib/guards"

type DetailRow = { label: string; value: string; href?: string }

type DetailCard = {
  position: number
  media: PreviewMedia | null
  headline: string | null
  description: string | null
  link: string | null
}

/** What people see in an ad. */
export type AdDetails = {
  primaryText: string | null
  headline: string | null
  description: string | null
  button: string | null
  media: PreviewMedia | null
  verticalMedia: PreviewMedia | null
  cards: DetailCard[]
}

export type ObjectDetails = {
  settings: MetaAdsObject
  // One sentence for what it spends and who it reaches.
  summary: string | null
  // Interests by group: one of each group must match. Null when there's nothing to say.
  interests: string[][] | null
  ad: AdDetails | null
  rows: DetailRow[]
  // Why Praxis can't edit the ad.
  cannotEdit: string | null
  // Settings Praxis can't read or change, named so nothing looks missing.
  otherSettings: string[]
  previewUrl: string | null
}

export type MetaAdsDetails = {
  objectType: MetaAdsObjectType
  objects: ObjectDetails[]
  notFound: string[]
}

export function parseMetaAdsDetails(value: unknown): MetaAdsDetails | null {
  if (
    !isRecord(value) ||
    !isOneOf(META_ADS_OBJECT_TYPES, value["object_type"]) ||
    !Array.isArray(value["objects"]) ||
    !isStringArray(value["not_found"]) ||
    !isCurrency(value["currency"])
  )
    return null
  const currency = value["currency"]
  const objectType = value["object_type"]
  const objects: ObjectDetails[] = []
  for (const item of value["objects"]) {
    if (!isRecord(item) || !isRecord(item["settings"]) || !isMetaAdsObject(item["settings"]))
      return null
    const targeting = isRecord(item["targeting"]) ? readableTargeting(item["targeting"]) : null
    const creative = isRecord(item["creative"]) ? item["creative"] : null
    const budget = budgetText(item["settings"], currency)
    const reach = targeting ? reachText(targeting) : null
    const cannotEdit = stringValue(creative?.["cannot_edit"])
    const previewUrl = stringValue(item["preview_url"])
    objects.push({
      settings: item["settings"],
      summary: reach ? summaryText(budget, reach) : null,
      interests: targeting && has(targeting, "detailed") ? interestGroups(targeting) : null,
      ad: creative ? adDetails(creative) : null,
      rows: [
        ...(reach ? [] : rowsOf([["Budget", budget]])),
        ...(targeting ? targetingRows(targeting, reach !== null) : []),
        ...settingRows(item["settings"], objectType, currency),
        ...(creative ? creativeRows(creative) : []),
      ],
      cannotEdit,
      // An ad Praxis can't edit lists its whole creative there, which its reason covers.
      otherSettings: [targeting, cannotEdit ? null : creative].flatMap((details) =>
        otherSettings(details)
      ),
      previewUrl: previewUrl?.startsWith("https://") ? previewUrl : null,
    })
  }
  return { objectType, objects, notFound: value["not_found"] }
}

function rowsOf(pairs: [label: string, value: string | null][]): DetailRow[] {
  return pairs.flatMap(([label, value]) => (value ? [{ label, value }] : []))
}

function token(value: string | null): string | null {
  return value ? titleCaseToken(value.toLowerCase(), value) : null
}

/** Meta's 65+ has no upper limit, which the shared targeting text reads from a missing number. */
function readableTargeting(targeting: Record<string, unknown>): Record<string, unknown> {
  const maximum = Number(targeting["age_max"])
  return { ...targeting, age_max: Number.isInteger(maximum) ? maximum : null }
}

/** A null field holds what Praxis can't read, so nothing is said about it. */
function has(targeting: Record<string, unknown>, key: string): boolean {
  return targeting[key] !== null && targeting[key] !== undefined
}

const CAMPAIGN_PERIODS = { daily: "a day", lifetime: "in total" }

function budgetText({ budget }: MetaAdsObject, currency: string): string | null {
  if (!budget) return null
  const amount = budget.amount ? formatCurrencyAmount(budget.amount, currency) : null
  if (budget.kind !== "campaign")
    return amount ? `${amount} ${budget.kind === "lifetime" ? "in total" : "a day"}` : null
  const period = budget.period ? CAMPAIGN_PERIODS[budget.period] : null
  return amount && period
    ? `${amount} ${period}, set on its campaign`
    : "Uses its campaign's budget"
}

/** Who and where, when Praxis can read both. */
function reachText(targeting: Record<string, unknown>): string | null {
  const known = ["locations", "age_min", "genders"].every((key) => has(targeting, key))
  return known ? (targetingSentences(targeting)[0] ?? null) : null
}

function summaryText(budget: string | null, reach: string): string {
  const who = `${reach.charAt(0).toLowerCase()}${reach.slice(1)}`
  if (!budget) return `Reaches ${who}`
  return `${budget}${budget.endsWith("set on its campaign") ? "," : ""} to reach ${who}`
}

function interestGroups(targeting: Record<string, unknown>): string[][] {
  return detailedGroups(targeting)
    .map((group) => group.map(itemName))
    .filter((group) => group.length > 0)
}

function settingRows(
  settings: MetaAdsObject & Record<string, unknown>,
  objectType: MetaAdsObjectType,
  currency: string
): DetailRow[] {
  const { end_time: end, start_time: start } = settings
  const money = (key: string) => {
    const amount = stringValue(settings[key])
    return amount ? formatCurrencyAmount(amount, currency) : null
  }
  const attribution = parseAttribution(settings["attribution"])
  const frequency = parseFrequencyCap(settings["frequency_cap"])
  const hours = parseAdSchedule(settings["ad_schedule"])
  const endText = end ? `until ${formatDateTime(end)}` : objectType === "ad" ? null : "no end date"
  return rowsOf([
    ["Objective", objectType === "campaign" ? token(settings.objective) : null],
    ["Goal", token(settings.optimization_goal)],
    [
      "Schedule",
      start || end
        ? [start ? `From ${formatDateTime(start)}` : null, endText].filter(Boolean).join(", ")
        : null,
    ],
    ["Ad Hours", hours ? formatAdSchedule(hours) : null],
    ["Spending Limit", money("spend_limit")],
    ["Least Spend a Day", money("min_daily_spend")],
    ["Most Spend a Day", money("max_daily_spend")],
    ["Least Spend in Total", money("min_lifetime_spend")],
    ["Most Spend in Total", money("max_lifetime_spend")],
    ["Bid Strategy", token(settings.bid_strategy)],
    ["Bid Amount", money("bid_amount")],
    ["Minimum ROAS", stringValue(settings["min_roas"])],
    ["Frequency Cap", frequency ? formatFrequencyCap(frequency) : null],
    ["Attribution", attribution ? formatAttribution(attribution) : null],
    ["EU Payer", stringValue(settings["eu_payer"])],
    ["EU Beneficiary", stringValue(settings["eu_beneficiary"])],
    ["Review Notes", [...(settings.review_reasons ?? []), ...(settings.issues ?? [])].join(" ")],
  ])
}

/** Who and where the ad set reaches, beyond what its summary sentence says. */
function targetingRows(targeting: Record<string, unknown>, summarised: boolean): DetailRow[] {
  const languages = stringList(targeting["languages"]).length
  const advantage = targeting["advantage_audience"]
  const excluded = targetingItems(targeting["excluded_locations"]).map(placeName)
  const custom = [targeting["audiences"], targeting["excluded_audiences"]].some(
    (list) => targetingItems(list).length > 0
  )
  return rowsOf([
    ["Places", !summarised && has(targeting, "locations") ? placesText(targeting) : null],
    [
      "People",
      !summarised && has(targeting, "age_min") && has(targeting, "genders")
        ? peopleText(targeting)
        : null,
    ],
    ["Not In", summarised ? excluded.join(", ") : null],
    [
      "Who in These Places",
      targeting["location_types"] === "home" ? "Only people who live there" : null,
    ],
    ["Custom Audiences", custom ? audiencesText(targeting) : null],
    ["Languages", languages > 0 ? `${String(languages)} chosen` : null],
    ["Widen Audience", typeof advantage === "boolean" ? (advantage ? "On" : "Off") : null],
    ["Where Ads Show", has(targeting, "placements") ? whereText(targeting) : null],
  ])
}

/** The ad's words and media: from its edit fields, or what Praxis could find in an ad it can't edit. */
function adDetails(creative: Record<string, unknown>): AdDetails | null {
  const content = [creative["content"], creative["shown"]].find(isRecord)
  if (!content) return null
  const button = stringValue(content["call_to_action"])
  const cards = Array.isArray(content["cards"]) ? content["cards"].filter(isRecord) : []
  const ad: AdDetails = {
    primaryText: nodeText(content["primary_text"]),
    headline: nodeText(content["headline"]),
    description: nodeText(content["description"]),
    button: button && button !== "NO_BUTTON" ? fieldOptionLabel(button) : null,
    media: previewMedia(content["media"]) ?? parsePost(content["post"])?.picture ?? null,
    verticalMedia: previewMedia(content["vertical_media"]),
    cards: cards.map((card, index) => ({
      position: index + 1,
      media: previewMedia(card["media"]),
      headline: nodeText(card["headline"]),
      description: nodeText(card["description"]),
      link: stringValue(card["link"]),
    })),
  }
  return ad.media || ad.primaryText || ad.headline || ad.cards.length > 0 ? ad : null
}

function creativeRows(creative: Record<string, unknown>): DetailRow[] {
  const content = isRecord(creative["content"]) ? creative["content"] : {}
  const post = isRecord(content["post"]) ? content["post"] : null
  const disclaimer = isRecord(content["disclaimer"]) ? content["disclaimer"] : {}
  const link = stringValue(content["link"])
  return [
    ...rowsOf([
      [
        "Existing Post",
        post ? (post["source"] === "instagram" ? "Instagram post" : "Facebook post") : null,
      ],
    ]),
    ...(link
      ? [{ label: "Link", value: link, ...(/^https?:\/\//i.test(link) ? { href: link } : {}) }]
      : []),
    ...rowsOf([
      ["Link Tracking", stringValue(content["url_tags"])],
      [
        "Disclaimer",
        [nodeText(disclaimer["text"]), stringValue(disclaimer["url"])].filter(Boolean).join(" · "),
      ],
      ["Automatic Changes", stringList(creative["automatic_changes"]).join(", ") || "All off"],
    ]),
  ]
}

function otherSettings(details: Record<string, unknown> | null): string[] {
  const settings = Array.isArray(details?.["other_settings"]) ? details["other_settings"] : []
  return settings
    .filter(isRecord)
    .flatMap((item) => stringValue(item["setting"]) ?? [])
    .map(humanizeKey)
}
