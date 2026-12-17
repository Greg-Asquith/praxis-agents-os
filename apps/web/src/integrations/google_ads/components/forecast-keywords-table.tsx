// apps/web/src/integrations/google_ads/components/forecast-keywords-table.tsx

import { useState } from "react"
import { InfoIcon } from "lucide-react"

import { useInstructionAction } from "@/components/tool-ui/conversation-actions-context"
import { Button } from "@/components/ui/button"
import { DataTable, type DataColumn, type DataRow } from "@/components/ui/data-table"
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import {
  applyForecastInstruction,
  applyForecastLabel,
  budgetLabel,
  forecastBiddingLabel,
  forecastSummary,
  notCountedText,
  type KeywordForecast,
  type KeywordForecastResult,
} from "@/integrations/google_ads/lib/forecast-keywords"

const FORECAST_NOUN = ["forecast", "forecasts"] as const

function columns(result: KeywordForecastResult, sameBidding: boolean): DataColumn[] {
  const money = { currencyCode: result.currency, kind: "currency", unit: "currency-units" } as const
  // Google gives clicks or conversions, depending on the bidding strategy.
  const has = (key: keyof KeywordForecast) => result.forecasts.some((item) => item[key] !== null)
  return [
    { key: "budget", kind: "text", label: "Budget", width: 140 },
    { hidden: sameBidding, key: "bidding", kind: "text", label: "Bidding", width: 190 },
    ...(has("clicks")
      ? [{ key: "clicks", kind: "number", label: "Clicks", width: 90 } as const]
      : []),
    ...(has("conversions")
      ? [{ key: "conversions", kind: "number", label: "Conversions", width: 120 } as const]
      : []),
    { ...money, key: "cost", label: "Cost", width: 105 },
    ...(has("costPerConversion")
      ? [{ ...money, key: "cost_per_conversion", label: "Cost per Conversion", width: 160 }]
      : []),
    ...(has("averageCpc") ? [{ ...money, key: "average_cpc", label: "Avg CPC", width: 100 }] : []),
  ]
}

/** One row per forecast; the chosen one starts a governed turn that uses its settings. */
export function ForecastKeywordsTable({ result }: { result: KeywordForecastResult }) {
  const { available, error, send, sending } = useInstructionAction()
  const usable = result.forecasts.flatMap((item, index) => (item.problem === null ? [index] : []))
  const [chosen, setChosen] = useState<number | null>(() =>
    usable.length === 1 ? (usable[0] ?? null) : null
  )
  const forecast = chosen === null ? undefined : result.forecasts[chosen]
  const label = forecast ? applyForecastLabel(result, forecast) : null
  const biddings = new Set(
    result.forecasts.map((item) => forecastBiddingLabel(item, result.currency))
  )
  const sameBidding = biddings.size < 2
  const notCounted = notCountedText(result.notCounted)
  const empty = result.forecasts.some((item) => item.problem === null && item.cost === null)

  function renderCell(column: DataColumn, row: DataRow) {
    if (column.key !== "budget") return null
    const text = String(row["budget"])
    if (usable.length < 2) return <span className="font-medium">{text}</span>
    return (
      <label className="flex items-center gap-2 font-medium">
        <RadioGroupItem disabled={row["problem"] !== null} value={row["index"]} />
        {text}
      </label>
    )
  }

  return (
    <div className="flex min-w-0 flex-col gap-2">
      <p className="text-foreground/75 text-sm">
        {forecastSummary(result)}
        {sameBidding ? ` · ${[...biddings].join("")}` : null}
      </p>
      <RadioGroup
        aria-label="Forecast to use"
        onValueChange={(value) => {
          setChosen(Number(value))
        }}
        value={chosen}
      >
        <DataTable
          columns={columns(result, sameBidding)}
          exportFilename={`google-ads-${result.accountId}-forecast.csv`}
          renderCell={renderCell}
          rowDetails={false}
          rowNoun={FORECAST_NOUN}
          rows={result.forecasts.map((item, index) => ({
            average_cpc: item.averageCpc,
            bidding: forecastBiddingLabel(item, result.currency),
            budget: budgetLabel(item, result.currency),
            clicks: item.clicks,
            conversions: item.conversions,
            cost: item.cost,
            cost_per_conversion: item.costPerConversion,
            index,
            problem: item.problem,
          }))}
        />
      </RadioGroup>
      {result.forecasts.map((item) =>
        item.problem === null ? null : (
          <p
            className="text-destructive text-xs"
            key={`${item.dailyBudget}:${item.strategy}:${item.maxCpc ?? ""}`}
          >
            {budgetLabel(item, result.currency)}: {item.problem}
          </p>
        )
      )}
      <p className="text-muted-foreground flex items-start gap-1.5 text-xs">
        <InfoIcon aria-hidden className="mt-0.5 size-3.5 shrink-0" />
        <span>
          Google&apos;s estimate for the whole period, not a promise of results.
          {notCounted ? ` ${notCounted}` : null}
          {empty ? " Google has too little search data for some of these figures." : null}
        </span>
      </p>
      {label !== null || error ? (
        <div className="flex items-center justify-end gap-2">
          {error ? <span className="text-destructive text-xs">{error}</span> : null}
          {forecast && label !== null ? (
            <Button
              disabled={!available || sending}
              onClick={() => {
                void send(applyForecastInstruction(result, forecast))
              }}
              size="sm"
              type="button"
            >
              {label}
            </Button>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
