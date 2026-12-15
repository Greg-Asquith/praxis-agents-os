// apps/web/src/integrations/google_ads/lib/edit-outcomes.ts

import type { DataRow, DataTableTab } from "@/components/ui/data-table"
import { isRecord } from "@/lib/guards"

/** What the edit seam reports for each change. */
export type EditOutcome = "updated" | "already_set" | "failed" | "unverified"

const EDIT_OUTCOMES: readonly unknown[] = ["updated", "already_set", "failed", "unverified"]

export function isEditOutcome(value: unknown): value is EditOutcome {
  return EDIT_OUTCOMES.includes(value)
}

export const EDIT_OUTCOME_LABELS: Record<EditOutcome, string> = {
  already_set: "Already Set",
  failed: "Failed",
  unverified: "Unconfirmed",
  updated: "Changed",
}

export const EDIT_OUTCOME_BADGES = {
  already_set: "secondary",
  failed: "destructive",
  unverified: "warning",
  updated: "success",
} as const

/** Result tabs: All, then one per outcome, hidden while empty unless in `always`.
 *
 * Result tables put each row's outcome in `token`. */
export function outcomeTabs<T extends string>(
  labels: Record<T, string>,
  outcomes: readonly T[],
  always: readonly T[] = []
): DataTableTab[] {
  return [
    { id: "all", label: "All", match: () => true },
    ...outcomes.map((id) => ({
      hideWhenEmpty: !always.includes(id),
      id,
      label: labels[id],
      match: (row: DataRow) => row["token"] === id,
    })),
  ]
}

export const EDIT_OUTCOME_TABS = outcomeTabs(
  EDIT_OUTCOME_LABELS,
  ["updated", "already_set", "failed", "unverified"],
  ["updated", "already_set", "failed"]
)

/** A result's count per outcome, or null unless each is a whole number. */
export function parseOutcomeCounts<T extends string>(
  raw: unknown,
  outcomes: readonly T[]
): Record<T, number> | null {
  if (!isRecord(raw)) return null
  const counts = {} as Record<T, number>
  for (const outcome of outcomes) {
    const value = raw[outcome]
    if (typeof value !== "number" || !Number.isInteger(value) || value < 0) return null
    counts[outcome] = value
  }
  return counts
}

/** When a result left rows out to fit, how many keywords it shows of how many. */
export type TrimmedKeywords = { shown: number; total: number } | null

export function trimmedKeywords(
  raw: Record<string, unknown>,
  shown: number,
  counts: Record<string, number>
): TrimmedKeywords {
  if (raw["keywords_truncated"] !== true) return null
  return { shown, total: Object.values(counts).reduce((sum, count) => sum + count, 0) }
}

export function trimmedKeywordsNote(trimmed: TrimmedKeywords): string | null {
  if (trimmed === null) return null
  const total = trimmed.total.toLocaleString("en-GB")
  return `Showing ${trimmed.shown.toLocaleString("en-GB")} of ${total} keywords, problems first. Every keyword is in the Audit Log.`
}

/** Joins counts with their labels, such as "3 changed · 1 failed", leaving out counts of none. */
export function countsText(
  counts: readonly (readonly [total: number, label: string])[],
  separator = " · "
): string {
  return counts
    .filter(([total]) => total !== 0)
    .map(([total, label]) => `${String(total)} ${label}`)
    .join(separator)
}

/** Counts each outcome; `weight` is how many changes a row stands for, when not one. */
export function editOutcomeSummary<R extends { outcome: EditOutcome }>(
  rows: readonly R[],
  { inReview = 0, weight = () => 1 }: { inReview?: number; weight?: (row: R) => number } = {}
): string {
  const count = (outcome: EditOutcome) =>
    rows.filter((row) => row.outcome === outcome).reduce((sum, row) => sum + weight(row), 0)
  return countsText([
    [count("updated"), "changed"],
    [inReview, "in review"],
    [count("already_set"), "already set"],
    [count("failed"), "failed"],
    [count("unverified"), "unconfirmed"],
  ])
}
