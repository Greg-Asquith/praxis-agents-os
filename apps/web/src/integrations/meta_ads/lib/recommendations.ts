// apps/web/src/integrations/meta_ads/lib/recommendations.ts

import { appConfig } from "@/integrations/contract"
import { isUntrustedNode, nodeText } from "@/components/tool-ui/untrusted-node"
import type { DataRow, DataTableGroup } from "@/components/ui/data-table"
import { adsManagerObjectUrl } from "@/integrations/meta_ads/lib/ads-manager-link"
import { isNonNegativeInteger, isOneOf, isRecord } from "@/lib/guards"

type Route = "update_budgets" | "update_ad_sets" | "update_targeting" | "advice" | "ads_manager"
type Level = "campaign" | "adset" | "ad"

type RecommendationObject = { level: Level; id: string; name: string | null }
type Recommendation = {
  type: string
  title: string
  route: Route
  objects: RecommendationObject[]
  score_points: number | null
  lift: string | null
  body: string | null
  ads_manager_url: string | null
}
type ScoreDay = { date: string; score: number }
export type MetaAdsRecommendations = {
  opportunity_score: number | null
  score_history: ScoreDay[]
  recommendations: Recommendation[]
  truncated: boolean
}

const ROUTES: ReadonlySet<Route> = new Set([
  "update_budgets",
  "update_ad_sets",
  "update_targeting",
  "advice",
  "ads_manager",
])
const LEVELS: ReadonlySet<Level> = new Set(["campaign", "adset", "ad"])
// Groups in the order the operator acts on them: changes Praxis makes, advice, then links.
const GROUPS = {
  praxis: { label: `${appConfig.shortName} Can Make This Change`, order: 0 },
  advice: { label: "Advice", order: 1 },
  ads_manager: { label: "Only in Ads Manager", order: 2 },
} as const
const NEXT_STEPS: Record<Route, string> = {
  update_budgets: "Change the budget",
  update_ad_sets: "Change the performance goal",
  update_targeting: "Change the audience or placements",
  advice: "Ask the agent how to act on it",
  ads_manager: "Open it in Ads Manager",
}

function isNullableText(value: unknown): value is string | null {
  return value === null || typeof value === "string"
}
function isScore(value: unknown): value is number {
  return isNonNegativeInteger(value) && value <= 100
}
function parseObject(value: unknown): RecommendationObject | null {
  if (
    !isRecord(value) ||
    !isOneOf(LEVELS, value["level"]) ||
    typeof value["id"] !== "string" ||
    !/^\d{1,128}$/.test(value["id"]) ||
    !isNullableText(value["name"])
  )
    return null
  return { level: value["level"], id: value["id"], name: value["name"] }
}
function isProviderText(value: unknown): boolean {
  return value === null || isUntrustedNode(value)
}
function parseRecommendation(value: unknown): Recommendation | null {
  if (
    !isRecord(value) ||
    typeof value["type"] !== "string" ||
    typeof value["title"] !== "string" ||
    !isOneOf(ROUTES, value["route"]) ||
    !Array.isArray(value["objects"]) ||
    !(value["score_points"] === null || isScore(value["score_points"])) ||
    !isProviderText(value["lift"]) ||
    !isProviderText(value["body"]) ||
    !isNullableText(value["ads_manager_url"])
  )
    return null
  const objects = value["objects"].map(parseObject)
  if (objects.some((item) => item === null)) return null
  const url = value["ads_manager_url"]
  return {
    type: value["type"],
    title: value["title"],
    route: value["route"],
    objects: objects as RecommendationObject[],
    score_points: value["score_points"],
    lift: nodeText(value["lift"]),
    body: nodeText(value["body"]),
    ads_manager_url: url?.startsWith("https://") ? url : null,
  }
}
function parseDay(value: unknown): ScoreDay | null {
  if (!isRecord(value) || typeof value["date"] !== "string" || !isScore(value["score"])) return null
  return { date: value["date"], score: value["score"] }
}

export function parseMetaAdsRecommendations(value: unknown): MetaAdsRecommendations | null {
  if (
    !isRecord(value) ||
    !(value["opportunity_score"] === null || isScore(value["opportunity_score"])) ||
    !Array.isArray(value["score_history"]) ||
    !Array.isArray(value["recommendations"]) ||
    typeof value["truncated"] !== "boolean"
  )
    return null
  const history = value["score_history"].map(parseDay)
  const recommendations = value["recommendations"].map(parseRecommendation)
  if (history.some((item) => item === null) || recommendations.some((item) => item === null))
    return null
  return {
    opportunity_score: value["opportunity_score"],
    score_history: history as ScoreDay[],
    recommendations: recommendations as Recommendation[],
    truncated: value["truncated"],
  }
}

/** "72 of 100, up 4 points over 14 days", from the score and its daily history. */
export function scoreLine(result: MetaAdsRecommendations): string {
  const { opportunity_score: score, score_history: history } = result
  if (score === null) return "Meta didn't return an opportunity score for this account."
  const line = `Opportunity score: ${String(score)} of 100`
  const first = history[0]
  if (!first || history.length < 2) return `${line}.`
  const change = score - first.score
  const days = `over ${String(history.length)} days`
  if (change === 0) return `${line}, unchanged ${days}.`
  const points = `${String(Math.abs(change))} ${Math.abs(change) === 1 ? "point" : "points"}`
  return `${line}, ${change > 0 ? "up" : "down"} ${points} ${days}.`
}

function groupKey(route: Route): keyof typeof GROUPS {
  return route === "advice" || route === "ads_manager" ? route : "praxis"
}

/** One row per recommendation, ordered by group; groups keep their first row's position. */
export function recommendationRows(result: MetaAdsRecommendations, accountId: string): DataRow[] {
  const rows = result.recommendations.map((item) => {
    const [first] = item.objects
    const objectUrl = first ? adsManagerObjectUrl(first.level, accountId, first.id) : null
    return {
      group: groupKey(item.route),
      title: item.title,
      objects: item.objects.map((object) => object.name ?? object.id).join(", ") || "This account",
      lift: item.lift,
      score_points: item.score_points,
      next_step: NEXT_STEPS[item.route],
      body: item.body,
      url: item.ads_manager_url ?? objectUrl,
      type: item.type,
    }
  })
  return rows.sort((a, b) => GROUPS[a.group].order - GROUPS[b.group].order)
}

export const RECOMMENDATION_GROUPS: DataTableGroup = {
  key: (row) => String(row["group"]),
  label: (key) => GROUPS[key as keyof typeof GROUPS].label,
}
