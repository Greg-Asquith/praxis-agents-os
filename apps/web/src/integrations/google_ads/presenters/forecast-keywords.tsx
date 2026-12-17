// apps/web/src/integrations/google_ads/presenters/forecast-keywords.tsx

import { ForecastKeywordsTable } from "@/integrations/google_ads/components/forecast-keywords-table"
import { parseKeywordForecast } from "@/integrations/google_ads/lib/forecast-keywords"
import { googleAdsProvider } from "@/integrations/google_ads/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"
import { compactDetails, stringDetail } from "@/integrations/tool-details"
import { isRecord } from "@/lib/guards"

export const googleAdsForecastKeywordsPresenter = defineIntegrationReadPresenter(
  googleAdsProvider,
  {
    ariaLabel: "Google Ads keyword forecast",
    emptyLabel: "No Google Ads accounts were queried.",
    heading: "Forecast Keywords",
    progressLabel: "Forecasting keywords…",
    tool: "google_ads_forecast_keywords",
    details: (args) =>
      isRecord(args)
        ? compactDetails([
            stringDetail(args["campaign"], "name", "Draft"),
            stringDetail(args["live_campaign"], "label", "Campaign"),
          ])
        : [],
    parseResult: parseKeywordForecast,
    render: (result) => <ForecastKeywordsTable result={result} />,
  }
)
