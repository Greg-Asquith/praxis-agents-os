// apps/web/src/features/knowledge/api/list-synced-containers.ts

import { queryOptions } from "@tanstack/react-query"

import { knowledgeQueryKeys } from "@/features/knowledge/api/list-documents"
import type { KbSyncedContainersResponse } from "@/features/knowledge/types"
import { apiRequest } from "@/lib/api/client"

export function syncedContainersQueryOptions() {
  return queryOptions({
    queryKey: knowledgeQueryKeys.syncedContainers(),
    queryFn: () => apiRequest<KbSyncedContainersResponse>("/kb/synced-containers"),
    staleTime: 15_000,
  })
}
