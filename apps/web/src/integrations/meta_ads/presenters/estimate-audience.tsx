// apps/web/src/integrations/meta_ads/presenters/estimate-audience.tsx

import { TriangleAlertIcon } from "lucide-react"

import { parseMetaAdsAudienceEstimate } from "@/integrations/meta_ads/lib/targeting"
import {
  audiencesText,
  interestsText,
  peopleText,
  placesText,
  widenText,
} from "@/integrations/meta_ads/lib/targeting-edits"
import { metaAdsProvider } from "@/integrations/meta_ads/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"
import { isRecord } from "@/lib/guards"

function hasItems(value: unknown): boolean {
  return Array.isArray(value) && value.length > 0
}

function targetingRows(targeting: Record<string, unknown>): [string, string][] {
  const rows: [string, string][] = [
    ["Locations", placesText(targeting)],
    ["Age and Gender", peopleText(targeting)],
  ]
  if (hasItems(targeting["detailed"])) rows.push(["Interests", interestsText(targeting)])
  if (hasItems(targeting["audiences"]) || hasItems(targeting["excluded_audiences"]))
    rows.push(["Audiences", audiencesText(targeting)])
  rows.push(["Widen Audience", widenText(targeting)])
  return rows
}

export const metaAdsEstimateAudiencePresenter = defineIntegrationReadPresenter(metaAdsProvider, {
  ariaLabel: "Meta Ads audience estimate",
  emptyLabel: "No Meta Ads accounts were queried.",
  heading: "Estimate Meta Ads Audience",
  progressLabel: "Estimating Meta Ads audience…",
  tool: "meta_ads_estimate_audience",
  parseResult: parseMetaAdsAudienceEstimate,
  render: (result, _entry, args) => {
    const targeting = isRecord(args) && isRecord(args["targeting"]) ? args["targeting"] : null
    return (
      <div className="grid min-w-0 gap-3">
        <p className="text-sm">
          {result.range ? (
            <>
              Meta estimates this targeting reaches{" "}
              <span className="font-semibold">{result.range}</span> a month.
            </>
          ) : (
            "Meta returned no estimate for this targeting."
          )}
        </p>
        {result.notes.map((note) => (
          <p
            key={note}
            className="border-warning/40 bg-warning/10 text-warning-text flex items-start gap-2 rounded-lg border px-3 py-2 text-sm"
            role="note"
          >
            <TriangleAlertIcon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
            {note}
          </p>
        ))}
        {targeting ? (
          <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm">
            {targetingRows(targeting).map(([label, text]) => (
              <div key={label} className="col-span-2 grid grid-cols-subgrid">
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="wrap-anywhere">{text}</dd>
              </div>
            ))}
          </dl>
        ) : null}
        <p className="text-muted-foreground text-xs">
          An estimate, not a promise. Meta&apos;s figure changes with budget, placements and time of
          year.
        </p>
      </div>
    )
  },
})
