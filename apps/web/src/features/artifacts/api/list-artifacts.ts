// apps/web/src/features/artifacts/api/list-artifacts.ts

import { queryOptions } from "@tanstack/react-query"

import type {
  ArtifactListResponse,
  ArtifactScope,
  ArtifactSortDirection,
  ArtifactSortField,
  ArtifactType,
} from "@/features/artifacts/types"
import { apiRequest } from "@/lib/api/client"
import { createWorkspaceScopedQueryKeys } from "@/lib/workspace"

const baseArtifactQueryKeys = createWorkspaceScopedQueryKeys("artifacts")

export const artifactQueryKeys = {
  ...baseArtifactQueryKeys,
  content: (artifactId: string, versionId: string) =>
    [...artifactQueryKeys.detail(artifactId), "content", versionId] as const,
  shares: (artifactId: string) => [...artifactQueryKeys.detail(artifactId), "shares"] as const,
}

export type ListArtifactsParams = {
  artifactType?: ArtifactType
  limit?: number
  offset?: number
  scope?: ArtifactScope
  search?: string
  sortBy?: ArtifactSortField
  sortDirection?: ArtifactSortDirection
}

async function listArtifacts({
  artifactType,
  limit = 50,
  offset = 0,
  scope,
  search,
  sortBy = "updated_at",
  sortDirection = "desc",
}: ListArtifactsParams = {}) {
  return apiRequest<ArtifactListResponse>("/artifacts/", {
    query: {
      artifact_type: artifactType,
      limit,
      offset,
      scope,
      search,
      sort_by: sortBy,
      sort_direction: sortDirection,
    },
  })
}

export function artifactsQueryOptions(params: ListArtifactsParams = {}) {
  return queryOptions({
    queryKey: artifactQueryKeys.list(params),
    queryFn: () => listArtifacts(params),
    staleTime: 30_000,
  })
}
