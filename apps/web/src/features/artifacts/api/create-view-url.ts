// apps/web/src/features/artifacts/api/create-view-url.ts

import { queryOptions } from "@tanstack/react-query"

import type { ArtifactViewGrant } from "@/features/artifacts/types"
import { apiRequest } from "@/lib/api/client"
import { signedViewUrlQueryDefaults } from "@/lib/signed-view-url"
import { createWorkspaceScopedQueryKeys } from "@/lib/workspace"

// Outside the artifact keys, so refreshing an artifact never reloads the page in its frame.
const artifactViewUrlQueryKeys = createWorkspaceScopedQueryKeys("artifact-view-urls")

export function createArtifactViewUrl(artifactId: string, versionId: string) {
  return apiRequest<ArtifactViewGrant>(`/artifacts/${artifactId}/versions/${versionId}/view-url`)
}

export function artifactViewUrlQueryOptions(artifactId: string, versionId: string) {
  return queryOptions({
    ...signedViewUrlQueryDefaults,
    queryKey: [...artifactViewUrlQueryKeys.detail(artifactId), versionId] as const,
    queryFn: () => createArtifactViewUrl(artifactId, versionId),
  })
}
