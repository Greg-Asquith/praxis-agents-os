// apps/web/src/integrations/meta_ads/presenters/check-delivery.tsx

import { EmptyResult } from "@/components/tool-ui/empty-result"
import { OutcomeSummary } from "@/components/tool-ui/outcome-summary"
import { Badge } from "@/components/ui/badge"
import { DataTable, type DataColumn } from "@/components/ui/data-table"
import { MetaAdsLink } from "@/integrations/meta_ads/components/outcome-table"
import {
  DELIVERY_STATES,
  DELIVERY_TABS,
  deliveryCounts,
  deliveryRows,
  parseMetaAdsDelivery,
  type DeliveryState,
} from "@/integrations/meta_ads/lib/delivery-check"
import { metaAdsProvider } from "@/integrations/meta_ads/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"
import { compactDetails, listDetail } from "@/integrations/tool-details"

const columns: DataColumn[] = [
  { key: "state", label: "Result", kind: "text", width: 150 },
  { key: "level", label: "Level", kind: "text", width: 90 },
  { key: "name", label: "Name", kind: "text", width: 200 },
  { key: "problem", label: "Problem", kind: "text", width: "auto" },
  { key: "fix", label: "Fix", kind: "text", width: 240 },
  { key: "meta_text", label: "Meta Says", kind: "text", width: 240 },
  { key: "effective_status", label: "Delivery Status", kind: "status", hidden: true },
  { key: "id", label: "ID", kind: "id", hidden: true },
]

function headline(counts: Record<DeliveryState, number>): string {
  if (counts.blocks > 0)
    return "Something is stopping delivery. Start with the Blocks Delivery rows."
  if (counts.limits > 0) return "Ads can deliver, but some problems limit delivery."
  return "Nothing is stopping delivery."
}

export const metaAdsCheckDeliveryPresenter = defineIntegrationReadPresenter(metaAdsProvider, {
  ariaLabel: "Meta Ads delivery check",
  emptyLabel: "No Meta Ads accounts were checked.",
  heading: "Check Meta Ads delivery",
  progressLabel: "Checking Meta Ads delivery…",
  tool: "meta_ads_check_delivery",
  details: (args) => compactDetails([listDetail(args, "campaign_ids", "Campaign IDs")]),
  parseResult: parseMetaAdsDelivery,
  render: (result, entry) => {
    const rows = deliveryRows(result, entry.externalId)
    const counts = deliveryCounts(rows)
    return (
      <div className="grid min-w-0 gap-3">
        <ul className="grid gap-1 text-sm">
          <li>{headline(counts)}</li>
          {result.truncated ? (
            <li className="text-muted-foreground">
              Only the first {result.object_count.toLocaleString("en-GB")} campaigns, ad sets, and
              ads were checked. Ask for specific campaigns to check the rest.
            </li>
          ) : null}
        </ul>
        {rows.length > 0 ? (
          <DataTable
            columns={columns}
            rows={rows}
            pageSize={25}
            rowNoun={["check", "checks"]}
            {...(counts.ok < rows.length ? { tabs: DELIVERY_TABS } : {})}
            exportFilename={`meta-ads-${entry.externalId}-delivery.csv`}
            summary={
              <OutcomeSummary
                items={[
                  { count: counts.blocks, label: "Blocking", tone: "danger" },
                  { count: counts.limits, label: "Limiting", tone: "warning" },
                  { count: counts.advice, label: "Advice" },
                  { count: counts.ok, label: "OK", tone: "success" },
                ]}
              />
            }
            renderCell={(column, row) => {
              if (column.key === "state") {
                const state = DELIVERY_STATES[row["state_key"] as DeliveryState]
                return <Badge variant={state.badge}>{state.label}</Badge>
              }
              if (column.key === "name" && typeof row["url"] === "string") {
                return <MetaAdsLink href={row["url"]}>{String(row["name"])}</MetaAdsLink>
              }
              return null
            }}
          />
        ) : (
          <EmptyResult>No campaigns, ad sets, or ads are on in this account.</EmptyResult>
        )}
      </div>
    )
  },
})
