// apps/web/src/integrations/meta_ads/lib/delivery-check.ts

import type { DataRow, DataTableTab } from "@/components/ui/data-table"
import { adsManagerObjectUrl } from "@/integrations/meta_ads/lib/ads-manager-link"
import { isNonNegativeInteger, isOneOf, isRecord, isStringArray } from "@/lib/guards"

type Severity = "blocks" | "limits" | "advice"
type Level = "campaign" | "adset" | "ad"
export type DeliveryState = Severity | "ok"

type DeliveryProblem = {
  severity: Severity
  explanation: string
  fix: string | null
  meta_text: string[]
}
type DeliveryObject = {
  level: Level
  id: string
  name: string | null
  effective_status: string | null
  problems: DeliveryProblem[]
}
export type MetaAdsDelivery = {
  account_problems: DeliveryProblem[]
  objects: DeliveryObject[]
  object_count: number
  problem_count: number
  truncated: boolean
}

export const DELIVERY_STATES: Record<
  DeliveryState,
  { badge: "destructive" | "warning" | "secondary" | "success"; label: string }
> = {
  blocks: { badge: "destructive", label: "Blocks Delivery" },
  limits: { badge: "warning", label: "Limits Delivery" },
  advice: { badge: "secondary", label: "Advice" },
  ok: { badge: "success", label: "OK" },
}

export const DELIVERY_TABS: DataTableTab[] = [
  {
    hideWhenEmpty: true,
    id: "problems",
    label: "Problems",
    match: (row) => row["state_key"] !== "ok",
  },
  { id: "all", label: "All", match: () => true },
]

const SEVERITIES: ReadonlySet<Severity> = new Set(["blocks", "limits", "advice"])
const LEVELS: ReadonlySet<Level> = new Set(["campaign", "adset", "ad"])
const LEVEL_LABELS = { account: "Account", campaign: "Campaign", adset: "Ad Set", ad: "Ad" }

function isNullableText(value: unknown): value is string | null {
  return value === null || (typeof value === "string" && value.length <= 512)
}
function isProblem(value: unknown): value is DeliveryProblem {
  return (
    isRecord(value) &&
    isOneOf(SEVERITIES, value["severity"]) &&
    typeof value["explanation"] === "string" &&
    isNullableText(value["fix"]) &&
    isStringArray(value["meta_text"])
  )
}
function isProblemList(value: unknown): value is DeliveryProblem[] {
  return Array.isArray(value) && value.every(isProblem)
}
function isDeliveryObject(value: unknown): value is DeliveryObject {
  return (
    isRecord(value) &&
    isOneOf(LEVELS, value["level"]) &&
    typeof value["id"] === "string" &&
    /^\d{1,128}$/.test(value["id"]) &&
    isNullableText(value["name"]) &&
    isNullableText(value["effective_status"]) &&
    isProblemList(value["problems"])
  )
}

export function parseMetaAdsDelivery(value: unknown): MetaAdsDelivery | null {
  if (
    !isRecord(value) ||
    !isProblemList(value["account_problems"]) ||
    !Array.isArray(value["objects"]) ||
    !value["objects"].every(isDeliveryObject) ||
    !isNonNegativeInteger(value["object_count"]) ||
    !isNonNegativeInteger(value["problem_count"]) ||
    typeof value["truncated"] !== "boolean"
  )
    return null
  return {
    account_problems: value["account_problems"],
    objects: value["objects"],
    object_count: value["object_count"],
    problem_count: value["problem_count"],
    truncated: value["truncated"],
  }
}

/** One row per problem, then one per object with none; the server sends problems first. */
export function deliveryRows(result: MetaAdsDelivery, accountId: string): DataRow[] {
  const problemRow = (problem: DeliveryProblem) => ({
    ...stateCells(problem.severity),
    problem: problem.explanation,
    meta_text: problem.meta_text.join(" ") || null,
    fix: problem.fix,
  })
  const rows: DataRow[] = result.account_problems.map((problem) => ({
    ...problemRow(problem),
    level: LEVEL_LABELS.account,
    name: "This ad account",
    url: null,
    effective_status: null,
    id: accountId,
  }))
  for (const object of result.objects) {
    const base = {
      level: LEVEL_LABELS[object.level],
      name: object.name ?? "Unnamed",
      url: adsManagerObjectUrl(object.level, accountId, object.id),
      effective_status: object.effective_status,
      id: object.id,
    }
    if (object.problems.length === 0)
      rows.push({ ...base, ...stateCells("ok"), problem: null, meta_text: null, fix: null })
    else for (const problem of object.problems) rows.push({ ...base, ...problemRow(problem) })
  }
  return rows
}

// The label is the cell and the export; the key drives the badge, tabs, and counts.
function stateCells(state: DeliveryState) {
  return { state: DELIVERY_STATES[state].label, state_key: state }
}

export function deliveryCounts(rows: readonly DataRow[]): Record<DeliveryState, number> {
  const counts: Record<DeliveryState, number> = { blocks: 0, limits: 0, advice: 0, ok: 0 }
  for (const row of rows) counts[row["state_key"] as DeliveryState] += 1
  return counts
}
