// apps/web/src/features/knowledge/api/browse-integration-sources.ts

import { infiniteQueryOptions, useInfiniteQuery } from "@tanstack/react-query"

import { knowledgeQueryKeys } from "@/features/knowledge/api/list-documents"
import type {
  KbIntegrationSourceReference,
  KbIntegrationSourceSearchPage,
} from "@/features/knowledge/types"
import { apiRequest } from "@/lib/api/client"

export type BrowseIntegrationSourcesRequest = {
  integrationResourceId: string
  // Null browses the top level of the resource.
  parent: KbIntegrationSourceReference | null
}

export function browseIntegrationSourcesQueryOptions(
  request: BrowseIntegrationSourcesRequest | null
) {
  const params = {
    integrationResourceId: request?.integrationResourceId ?? "",
    parent: request?.parent ?? null,
  }
  return infiniteQueryOptions({
    queryKey: knowledgeQueryKeys.integrationSourceBrowse(params),
    queryFn: ({ pageParam }) =>
      apiRequest<KbIntegrationSourceSearchPage>("/kb/integration-sources/browse", {
        body: {
          cursor: pageParam,
          integration_resource_id: params.integrationResourceId,
          limit: 50,
          parent: params.parent,
        },
        method: "POST",
      }),
    enabled: request !== null,
    getNextPageParam: (page) => page.next_cursor,
    initialPageParam: null as string | null,
    staleTime: 15_000,
  })
}

export function useIntegrationSourceBrowseQuery(request: BrowseIntegrationSourcesRequest | null) {
  return useInfiniteQuery(browseIntegrationSourcesQueryOptions(request))
}
