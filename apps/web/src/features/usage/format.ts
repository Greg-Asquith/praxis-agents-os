// apps/web/src/features/usage/format.ts

import type {
  ModelPricing,
  PricingCoverage,
  TokenCounts,
  UsageBreakdownRow,
} from "@/features/usage/types"
import { titleCaseToken } from "@/lib/format"

const INTEGER_FORMATTER = new Intl.NumberFormat(undefined, { notation: "compact" })
const USD_FORMATTER = new Intl.NumberFormat("en-US", {
  currency: "USD",
  maximumFractionDigits: 4,
  minimumFractionDigits: 2,
  style: "currency",
})
const PERCENT_FORMATTER = new Intl.NumberFormat(undefined, {
  maximumFractionDigits: 1,
  style: "percent",
})

export function formatTokenCount(value: number) {
  return INTEGER_FORMATTER.format(value)
}

export function formatUsd(value: string | null) {
  return value === null ? "—" : USD_FORMATTER.format(Number(value))
}

export function formatShare(value: string | null) {
  return value === null ? "—" : PERCENT_FORMATTER.format(Number(value))
}

export function totalTokens(tokens: TokenCounts) {
  return tokens.input + tokens.cache_read + tokens.cache_write + tokens.output
}

export function groupPurposeBreakdownRows(rows: UsageBreakdownRow[]): UsageBreakdownRow[] {
  const groups = new Map<
    string,
    Omit<UsageBreakdownRow, "token_share" | "priced_cost_share"> & { pricedCost: number }
  >()

  for (const row of rows) {
    // Purposes that share a label, such as web search and web fetch, show as one row.
    const label = row.label
    const current = groups.get(label) ?? emptyGroup(row.key, label)
    current.tokens_by_class.input += row.tokens_by_class.input
    current.tokens_by_class.cache_read += row.tokens_by_class.cache_read
    current.tokens_by_class.cache_write += row.tokens_by_class.cache_write
    current.tokens_by_class.output += row.tokens_by_class.output
    current.requests += row.requests
    current.pricing_coverage.priced_tokens += row.pricing_coverage.priced_tokens
    current.pricing_coverage.unpriced_tokens += row.pricing_coverage.unpriced_tokens
    current.pricing_coverage.priced_requests += row.pricing_coverage.priced_requests
    current.pricing_coverage.unpriced_requests += row.pricing_coverage.unpriced_requests
    current.pricing_coverage.priced_image_generations +=
      row.pricing_coverage.priced_image_generations
    current.pricing_coverage.unpriced_image_generations +=
      row.pricing_coverage.unpriced_image_generations
    current.pricing_coverage.priced_video_generations +=
      row.pricing_coverage.priced_video_generations
    current.pricing_coverage.unpriced_video_generations +=
      row.pricing_coverage.unpriced_video_generations
    if (row.estimated_cost_usd !== null) {
      current.estimated_cost_usd = "0"
      current.pricedCost += Number(row.estimated_cost_usd)
    }
    groups.set(label, current)
  }

  const grouped = [...groups.values()]
  const allTokens = grouped.reduce((sum, row) => sum + totalTokens(row.tokens_by_class), 0)
  const allPricedCost = grouped.reduce((sum, row) => sum + row.pricedCost, 0)
  return grouped.map(({ pricedCost, ...row }) => {
    const coveredTokens = row.pricing_coverage.priced_tokens + row.pricing_coverage.unpriced_tokens
    const coveredRequests =
      row.pricing_coverage.priced_requests + row.pricing_coverage.unpriced_requests
    return {
      ...row,
      estimated_cost_usd: row.estimated_cost_usd === null ? null : String(pricedCost),
      token_share: String(allTokens === 0 ? 0 : totalTokens(row.tokens_by_class) / allTokens),
      priced_cost_share:
        row.estimated_cost_usd === null || allPricedCost === 0
          ? null
          : String(pricedCost / allPricedCost),
      pricing_coverage: {
        ...row.pricing_coverage,
        token_coverage_percent: String(
          coveredTokens === 0 ? 0 : (row.pricing_coverage.priced_tokens / coveredTokens) * 100
        ),
        request_coverage_percent: String(
          coveredRequests === 0 ? 0 : (row.pricing_coverage.priced_requests / coveredRequests) * 100
        ),
      },
    }
  })
}

function emptyGroup(key: string, label: string) {
  const coverage: PricingCoverage = {
    priced_tokens: 0,
    unpriced_tokens: 0,
    token_coverage_percent: "0",
    priced_requests: 0,
    unpriced_requests: 0,
    request_coverage_percent: "0",
    priced_image_generations: 0,
    unpriced_image_generations: 0,
    priced_video_generations: 0,
    unpriced_video_generations: 0,
  }
  return {
    key,
    label,
    estimated_cost_usd: null,
    tokens_by_class: { input: 0, cache_read: 0, cache_write: 0, output: 0 },
    requests: 0,
    pricing_coverage: coverage,
    pricedCost: 0,
  }
}

type CatalogName = { provider: string; model: string; display_name: string }

// The parts of the model catalogue that name priced models.
type CatalogNames = {
  decision_models: CatalogName[]
  models: CatalogName[]
  providers: { provider: string; display_name: string }[]
}

export type ModelPricingRow = {
  available: boolean
  cache_read: number | null
  cache_write: number | null
  input: number | null
  model: string
  model_id: string
  output: number | null
  provider: string
}

/** Price rows named from the catalogue, models this deployment offers first; a zero rate is null. */
export function modelPricingRows(
  pricing: ModelPricing,
  catalog: CatalogNames | undefined
): ModelPricingRow[] {
  const catalogNames = new Map(
    [...(catalog?.models ?? []), ...(catalog?.decision_models ?? [])].map((entry) => [
      `${entry.provider}:${entry.model}`,
      entry.display_name,
    ])
  )
  const providerNames = new Map(
    (catalog?.providers ?? []).map((provider) => [provider.provider, provider.display_name])
  )
  const rows = pricing.models.map((price) => {
    const name = catalogNames.get(`${price.provider}:${price.model}`)
    return {
      available: name !== undefined,
      cache_read: rate(price.cache_read_usd_per_mtok),
      cache_write: rate(price.cache_write_usd_per_mtok),
      input: rate(price.input_usd_per_mtok),
      model: name ?? price.model,
      model_id: price.model,
      output: rate(price.output_usd_per_mtok),
      provider: providerNames.get(price.provider) ?? titleCaseToken(price.provider, price.provider),
    }
  })
  return rows.sort(
    (left, right) =>
      Number(right.available) - Number(left.available) ||
      left.provider.localeCompare(right.provider) ||
      left.model.localeCompare(right.model, undefined, { numeric: true })
  )
}

function rate(value: string) {
  const numeric = Number(value)
  return numeric === 0 ? null : numeric
}
