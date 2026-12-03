// apps/web/src/features/knowledge/api/list-synced-containers.ts

import { queryOptions } from "@tanstack/react-query"

import { knowledgeQueryKeys } from "@/features/knowledge/api/list-documents"
import type { KbSyncedContainersResponse } from "@/features/knowledge/types"
import { apiRequest } from "@/lib/api/client"

export function syncedContainersQueryOptions(
  // A check the person asked for updates the list when it finishes, so the list refetches.
  { checking = false }: { checking?: boolean } = {}
) {
  return queryOptions({
    queryKey: knowledgeQueryKeys.syncedContainers(),
    queryFn: () => apiRequest<KbSyncedContainersResponse>("/kb/synced-containers"),
    refetchInterval: checking ? 5_000 : false,
    staleTime: 15_000,
  })
}
