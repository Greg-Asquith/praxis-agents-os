// apps/web/src/features/knowledge/api/list-documents.ts

import { queryOptions } from "@tanstack/react-query"

import { hasActiveProcessing } from "@/features/knowledge/status"
import type { KbDocumentsListResponse, ListKbDocumentsParams } from "@/features/knowledge/types"
import { apiRequest } from "@/lib/api/client"
import { createWorkspaceScopedQueryKeys } from "@/lib/workspace"

const baseKnowledgeQueryKeys = createWorkspaceScopedQueryKeys("knowledge")

export const knowledgeQueryKeys = {
  ...baseKnowledgeQueryKeys,
  integrationSourceSearches: () =>
    [...baseKnowledgeQueryKeys.workspace(), "integration-source-search"] as const,
  integrationSourceSearch: (params: {
    integrationResourceId: string
    limit: number
    query: string
  }) => [...baseKnowledgeQueryKeys.workspace(), "integration-source-search", params] as const,
  integrationSourceBrowse: (params: {
    integrationResourceId: string
    parent: Record<string, unknown> | null
  }) => [...baseKnowledgeQueryKeys.workspace(), "integration-source-browse", params] as const,
  containerImports: () => [...baseKnowledgeQueryKeys.workspace(), "container-imports"] as const,
  syncedContainers: () => [...baseKnowledgeQueryKeys.workspace(), "synced-containers"] as const,
  searches: () => [...baseKnowledgeQueryKeys.workspace(), "search"] as const,
  search: (query: string) => [...baseKnowledgeQueryKeys.workspace(), "search", query] as const,
}

async function listDocuments({
  isPrivate,
  limit = 100,
  offset = 0,
  sourceType,
  status,
  scope,
  search,
}: ListKbDocumentsParams = {}) {
  return apiRequest<KbDocumentsListResponse>("/kb/documents", {
    query: {
      is_private: isPrivate,
      limit,
      offset,
      source_type: sourceType,
      status,
      scope,
      ...(search ? { search } : {}),
    },
  })
}

export function documentsQueryOptions(
  params: ListKbDocumentsParams = {},
  // A folder import adds documents over time, so the list refetches until it finishes.
  { importing = false }: { importing?: boolean } = {}
) {
  return queryOptions({
    queryKey: knowledgeQueryKeys.list(params),
    queryFn: () => listDocuments(params),
    refetchInterval: (query) =>
      importing || (query.state.data && hasActiveProcessing(query.state.data.documents))
        ? 5_000
        : false,
    staleTime: 15_000,
  })
}
