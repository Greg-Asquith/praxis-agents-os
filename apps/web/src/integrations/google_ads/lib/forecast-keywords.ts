// apps/web/src/integrations/google_ads/lib/forecast-keywords.ts

import { STRATEGY_LABELS } from "@/integrations/google_ads/lib/create-campaign"
import { dateRangeText } from "@/integrations/google_ads/lib/search-terms"
import { formatCurrencyAmount, formatGoogleAdsAccountId, pluralize } from "@/lib/format"
import {
  isDateString,
  isNullableFiniteNumber,
  isNullableString,
  isPositiveInteger,
  isNonNegativeInteger,
  isRecord,
  isStringArray,
  parseList,
  parsePositiveDecimal,
} from "@/lib/guards"

const STRATEGIES = ["MANUAL_CPC", "MAXIMIZE_CLICKS", "MAXIMIZE_CONVERSIONS"] as const
type ForecastStrategy = (typeof STRATEGIES)[number]

const GAP_LABELS: Record<string, string> = {
  display_expansion: "Display Network ads",
  excluded_locations: "excluded locations",
  negative_keywords: "negative keywords",
  radius_targets: "radius targets",
  search_partners: "search partners",
  target_cpa: "the target CPA",
}

export type KeywordForecast = {
  averageCpc: string | null
  changesBidding: boolean
  changesBudget: boolean
  clicks: number | null
  conversions: number | null
  cost: string | null
  costPerConversion: string | null
  dailyBudget: string
  maxCpc: string | null
  problem: string | null
  strategy: ForecastStrategy
}

export type KeywordForecastResult = {
  accountId: string
  adGroupCount: number
  // Null for a draft.
  campaignId: string | null
  campaignName: string
  currency: string
  endDate: string
  forecasts: KeywordForecast[]
  keywordCount: number
  languageCount: number
  languages: string[]
  locationCount: number
  locations: string[]
  notCounted: string[]
  startDate: string
}

function parseForecast(value: unknown): KeywordForecast | null {
  if (!isRecord(value)) return null
  const strategy = STRATEGIES.find((item) => item === value["strategy"])
  const dailyBudget = parsePositiveDecimal(value["daily_budget"])
  const averageCpc = value["average_cpc"] ?? null
  const clicks = value["clicks"] ?? null
  const conversions = value["conversions"] ?? null
  const cost = value["cost"] ?? null
  const costPerConversion = value["cost_per_conversion"] ?? null
  const maxCpc = value["max_cpc"] ?? null
  const problem = value["problem"] ?? null
  if (
    !strategy ||
    dailyBudget === null ||
    !isNullableString(averageCpc) ||
    !isNullableFiniteNumber(clicks) ||
    !isNullableFiniteNumber(conversions) ||
    !isNullableString(cost) ||
    !isNullableString(costPerConversion) ||
    !isNullableString(maxCpc) ||
    !isNullableString(problem)
  )
    return null
  return {
    averageCpc,
    changesBidding: value["changes_bidding"] === true,
    changesBudget: value["changes_budget"] === true,
    clicks,
    conversions,
    cost,
    costPerConversion,
    dailyBudget,
    maxCpc,
    problem,
    strategy,
  }
}

export function parseKeywordForecast(value: unknown): KeywordForecastResult | null {
  if (!isRecord(value)) return null
  const {
    account_id: accountId,
    ad_group_count: adGroupCount,
    campaign_id: campaignId = null,
    campaign_name: campaignName,
    currency,
    end_date: endDate,
    keyword_count: keywordCount,
    language_count: languageCount,
    languages,
    location_count: locationCount,
    locations,
    not_counted: notCounted,
    start_date: startDate,
  } = value
  const forecasts = parseList(value["forecasts"], parseForecast)
  if (
    !forecasts ||
    typeof accountId !== "string" ||
    !isPositiveInteger(adGroupCount) ||
    !isNullableString(campaignId) ||
    typeof campaignName !== "string" ||
    typeof currency !== "string" ||
    !isDateString(endDate) ||
    !isPositiveInteger(keywordCount) ||
    !isNonNegativeInteger(languageCount) ||
    !isStringArray(languages) ||
    !isNonNegativeInteger(locationCount) ||
    !isStringArray(locations) ||
    !isStringArray(notCounted) ||
    !isDateString(startDate)
  )
    return null
  return {
    accountId,
    adGroupCount,
    campaignId,
    campaignName,
    currency,
    endDate,
    forecasts,
    keywordCount,
    languageCount,
    languages,
    locationCount,
    locations,
    notCounted,
    startDate,
  }
}

function placesText(names: readonly string[], count: number, every: string): string {
  if (count === 0) return every
  const more = count - names.length
  return more > 0 ? `${names.join(", ")}, and ${String(more)} more` : names.join(", ")
}

/** What was forecast, on one line: its size, places, and dates. */
export function forecastSummary(result: KeywordForecastResult): string {
  const size =
    `${result.keywordCount.toLocaleString("en-GB")} ${pluralize(result.keywordCount, "keyword")} ` +
    `in ${String(result.adGroupCount)} ${pluralize(result.adGroupCount, "ad group")}`
  return [
    `${result.campaignId === null ? "Draft" : "Campaign"}: ${result.campaignName}`,
    size,
    placesText(result.locations, result.locationCount, "Every location"),
    placesText(result.languages, result.languageCount, "Every language"),
    dateRangeText(result),
  ].join(" · ")
}

export function budgetLabel(forecast: KeywordForecast, currency: string): string {
  return `${formatCurrencyAmount(forecast.dailyBudget, currency)} a Day`
}

export function forecastBiddingLabel(forecast: KeywordForecast, currency: string): string {
  const label = STRATEGY_LABELS[forecast.strategy]
  if (forecast.maxCpc === null) return label
  const bid = formatCurrencyAmount(forecast.maxCpc, currency)
  return `${label} · ${forecast.strategy === "MANUAL_CPC" ? bid : `Up to ${bid}`} a click`
}

/** What Google's forecast leaves out of this campaign, in one or two sentences, or null. */
export function notCountedText(notCounted: readonly string[]): string | null {
  const names = notCounted.flatMap((gap) => GAP_LABELS[gap] ?? [])
  const parts = [
    names.length > 0
      ? `It doesn't count ${new Intl.ListFormat("en-GB", { type: "disjunction" }).format(names)}.`
      : null,
    notCounted.includes("keyword_bids")
      ? "It uses one typical click bid in place of your different bids."
      : null,
  ].filter((part) => part !== null)
  return parts.length > 0 ? parts.join(" ") : null
}

/** The button for a forecast, or null when the live campaign already runs that way. */
export function applyForecastLabel(
  result: KeywordForecastResult,
  forecast: KeywordForecast
): string | null {
  if (result.campaignId === null)
    return forecast.changesBudget
      ? `Create This Campaign at ${budgetLabel(forecast, result.currency)}`
      : "Create This Campaign"
  if (forecast.changesBudget)
    return forecast.changesBidding ? "Use This Budget and Bidding" : "Use This Budget"
  return forecast.changesBidding ? "Use This Bidding" : null
}

/** What the card sends as the operator's own turn to use a forecast's settings.

Names the campaign by its ID or as the draft, never by a name the agent or an advertiser wrote.
A draft always names its budget and bidding, because one conversation can forecast several.
 */
export function applyForecastInstruction(
  result: KeywordForecastResult,
  forecast: KeywordForecast
): string {
  const account = `Google Ads account ${formatGoogleAdsAccountId(result.accountId)}`
  const draft = result.campaignId === null
  const changes = [
    draft || forecast.changesBudget
      ? `a daily budget of ${forecast.dailyBudget} ${result.currency}`
      : null,
    draft || forecast.changesBidding
      ? `${biddingInstruction(forecast, result.currency)} bidding`
      : null,
  ].filter((change) => change !== null)
  if (result.campaignId !== null)
    return `In ${account}, change campaign ${result.campaignId} to ${changes.join(" and ")}. Leave everything else as it is.`
  const size =
    `${String(result.keywordCount)} ${pluralize(result.keywordCount, "keyword")} in ` +
    `${String(result.adGroupCount)} ${pluralize(result.adGroupCount, "ad group")}`
  return (
    `Create the Search campaign you forecast in ${account} (the draft with ${size}), paused, ` +
    `with ${changes.join(" and ")}. Keep everything else as it is in the draft, and write any ` +
    "ads it still needs."
  )
}

function biddingInstruction(forecast: KeywordForecast, currency: string): string {
  const label = STRATEGY_LABELS[forecast.strategy]
  if (forecast.maxCpc === null) return label
  const bid = `${forecast.maxCpc} ${currency}`
  return forecast.strategy === "MANUAL_CPC"
    ? `${label} (a click bid of ${bid})`
    : `${label} (a maximum click bid of ${bid})`
}
