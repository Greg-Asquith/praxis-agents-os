// apps/web/src/integrations/meta_ads/presenters/recommendations.tsx

import { EmptyResult } from "@/components/tool-ui/empty-result"
import { DataTable, type DataColumn } from "@/components/ui/data-table"
import { MetaAdsLink } from "@/integrations/meta_ads/components/outcome-table"
import {
  RECOMMENDATION_GROUPS,
  parseMetaAdsRecommendations,
  recommendationRows,
  scoreLine,
} from "@/integrations/meta_ads/lib/recommendations"
import { metaAdsProvider } from "@/integrations/meta_ads/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"
import { compactDetails, listDetail } from "@/integrations/tool-details"

const columns: DataColumn[] = [
  { key: "title", label: "Suggestion", kind: "text", width: "auto" },
  { key: "objects", label: "Applies To", kind: "text", width: 200 },
  { key: "lift", label: "Meta's Estimate", kind: "text", width: 180 },
  { key: "score_points", label: "Score Points", kind: "number", width: 110 },
  { key: "next_step", label: "Next Step", kind: "text", width: 200 },
  { key: "body", label: "Meta Says", kind: "text", width: 260 },
  { key: "type", label: "Meta Type", kind: "id", hidden: true },
]

export const metaAdsRecommendationsPresenter = defineIntegrationReadPresenter(metaAdsProvider, {
  ariaLabel: "Meta Ads recommendations",
  emptyLabel: "No Meta Ads accounts were read.",
  heading: "Meta Ads recommendations",
  progressLabel: "Reading Meta Ads recommendations…",
  tool: "meta_ads_list_recommendations",
  details: (args) => compactDetails([listDetail(args, "adset_ids", "Ad Set IDs")]),
  parseResult: parseMetaAdsRecommendations,
  render: (result, entry) => {
    const rows = recommendationRows(result, entry.externalId)
    return (
      <div className="grid min-w-0 gap-3">
        <ul className="grid gap-1 text-sm">
          <li>{scoreLine(result)}</li>
          {result.truncated ? (
            <li className="text-muted-foreground">
              Only the first {rows.length.toLocaleString("en-GB")} recommendations are shown.
            </li>
          ) : null}
        </ul>
        {rows.length > 0 ? (
          <DataTable
            columns={columns}
            rows={rows}
            pageSize={25}
            groupBy={RECOMMENDATION_GROUPS}
            rowNoun={["recommendation", "recommendations"]}
            exportFilename={`meta-ads-${entry.externalId}-recommendations.csv`}
            renderCell={(column, row) => {
              if (column.key === "title" && typeof row["url"] === "string") {
                return <MetaAdsLink href={row["url"]}>{String(row["title"])}</MetaAdsLink>
              }
              return null
            }}
          />
        ) : (
          <EmptyResult>Meta has no recommendations for this account right now.</EmptyResult>
        )}
      </div>
    )
  },
})
