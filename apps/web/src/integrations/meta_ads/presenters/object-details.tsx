// apps/web/src/integrations/meta_ads/presenters/object-details.tsx

import { EmptyResult } from "@/components/tool-ui/empty-result"
import { ObjectDetailsList } from "@/integrations/meta_ads/components/object-details"
import { parseMetaAdsDetails } from "@/integrations/meta_ads/lib/object-details"
import { metaAdsProvider } from "@/integrations/meta_ads/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"
import { compactDetails, listDetail, stringDetail } from "@/integrations/tool-details"

export const metaAdsObjectDetailsPresenter = defineIntegrationReadPresenter(metaAdsProvider, {
  ariaLabel: "Meta Ads object details",
  emptyLabel: "No Meta Ads accounts were queried.",
  heading: "Get Meta Ads details",
  progressLabel: "Loading Meta Ads details…",
  tool: "meta_ads_get_object_details",
  details: (args) =>
    compactDetails([
      stringDetail(args, "object_type", "Type"),
      listDetail(args, "object_ids", "IDs"),
    ]),
  parseResult: parseMetaAdsDetails,
  render: (result, entry) => (
    <div className="grid min-w-0 gap-3">
      {result.objects.length > 0 ? (
        <ObjectDetailsList accountId={entry.externalId} details={result} />
      ) : (
        <EmptyResult>None of these are in this ad account.</EmptyResult>
      )}
      {result.objects.length > 0 && result.notFound.length > 0 ? (
        <p className="text-muted-foreground text-sm">
          Not in this ad account: {result.notFound.join(", ")}.
        </p>
      ) : null}
    </div>
  ),
})
