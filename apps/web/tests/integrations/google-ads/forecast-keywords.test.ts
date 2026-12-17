// apps/web/tests/integrations/google-ads/forecast-keywords.test.ts

import { createElement } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it } from "vitest"

import {
  applyForecastInstruction,
  applyForecastLabel,
  parseKeywordForecast,
} from "@/integrations/google_ads/lib/forecast-keywords"
import { googleAdsForecastKeywordsPresenter } from "@/integrations/google_ads/presenters/forecast-keywords"

const DATA = {
  account_id: "4821930571",
  currency: "GBP",
  campaign_id: null,
  campaign_name: "Trail Running",
  ad_group_count: 24,
  keyword_count: 900,
  locations: ["United Kingdom"],
  location_count: 1,
  languages: [],
  language_count: 0,
  start_date: "2026-12-01",
  end_date: "2026-12-31",
  forecasts: [
    {
      daily_budget: "30",
      strategy: "MAXIMIZE_CONVERSIONS",
      max_cpc: null,
      changes_budget: false,
      changes_bidding: false,
      clicks: null,
      average_cpc: null,
      cost: "908",
      conversions: 38,
      cost_per_conversion: "23.89",
      problem: null,
    },
    {
      daily_budget: "45",
      strategy: "MAXIMIZE_CLICKS",
      max_cpc: "1.2",
      changes_budget: true,
      changes_bidding: true,
      clicks: 2480,
      average_cpc: "0.55",
      cost: "1362",
      conversions: null,
      cost_per_conversion: null,
      problem: null,
    },
    {
      daily_budget: "0.5",
      strategy: "MAXIMIZE_CONVERSIONS",
      changes_budget: true,
      changes_bidding: false,
      problem: "The minimum budget is £1.",
    },
  ],
  not_counted: ["negative_keywords", "target_cpa"],
}

function forecastOf(data: unknown, index: number) {
  const result = parseKeywordForecast(data)
  const forecast = result?.forecasts[index]
  if (!result || !forecast) throw new Error("expected a forecast")
  return { forecast, result }
}

describe("Google Ads keyword forecast", () => {
  it("renders each forecast, with the reason for one Google refused", () => {
    const html = renderToStaticMarkup(
      createElement(
        "div",
        null,
        googleAdsForecastKeywordsPresenter.render({
          activity: {
            id: "forecast-1",
            kind: "result",
            name: "google_ads_forecast_keywords",
            status: "completed",
            args: { campaign: { name: "Trail Running" } },
            result: {
              results: [
                {
                  provider_key: "google_ads",
                  display_name: "Northwind",
                  external_id: "4821930571",
                  status: "success",
                  data: DATA,
                  error_message: null,
                },
              ],
            },
          },
          compact: false,
          defaultOpen: true,
          live: false,
          providerKey: "google_ads",
        })
      )
    )

    expect(html).toContain("£23.89")
    expect(html).toContain("The minimum budget is £1.")
  })

  it("asks for the draft with its budget and bidding, and no supplied names", () => {
    const own = forecastOf(DATA, 0)
    const changed = forecastOf(DATA, 1)

    expect(applyForecastInstruction(own.result, own.forecast)).toContain(
      "a daily budget of 30 GBP and Maximise Conversions bidding"
    )
    const instruction = applyForecastInstruction(changed.result, changed.forecast)
    expect(instruction).toContain(
      "a daily budget of 45 GBP and Maximise Clicks (a maximum click bid of 1.2 GBP) bidding"
    )
    expect(instruction).toContain("paused")
    expect(instruction).not.toContain("Trail Running")
  })

  it("offers nothing to apply when a live campaign already runs that way", () => {
    const live = { ...DATA, campaign_id: "10" }
    const own = forecastOf(live, 0)
    const changed = forecastOf(live, 1)

    expect(applyForecastLabel(own.result, own.forecast)).toBeNull()
    expect(applyForecastInstruction(changed.result, changed.forecast)).toContain("campaign 10")
  })

  it("refuses a forecast with an unknown bidding strategy", () => {
    const [first] = DATA.forecasts
    expect(
      parseKeywordForecast({ ...DATA, forecasts: [{ ...first, strategy: "TARGET_ROAS" }] })
    ).toBeNull()
  })
})
