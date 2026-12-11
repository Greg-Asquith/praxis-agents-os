// apps/web/src/features/artifacts/api/create-view-url.ts

import { queryOptions } from "@tanstack/react-query"

import { artifactQueryKeys } from "@/features/artifacts/api/list-artifacts"
import type { ArtifactViewGrant } from "@/features/artifacts/types"
import { apiRequest } from "@/lib/api/client"
import { signedViewUrlQueryDefaults } from "@/lib/signed-view-url"

export function createArtifactViewUrl(artifactId: string, versionId: string) {
  return apiRequest<ArtifactViewGrant>(`/artifacts/${artifactId}/versions/${versionId}/view-url`)
}

export function artifactViewUrlQueryOptions(artifactId: string, versionId: string) {
  return queryOptions({
    ...signedViewUrlQueryDefaults,
    queryKey: [...artifactQueryKeys.detail(artifactId), "view-url", versionId] as const,
    queryFn: () => createArtifactViewUrl(artifactId, versionId),
  })
}
