// apps/web/src/features/artifacts/api/run-artifact-model-call.ts

import type { ArtifactModelResult } from "@/features/artifacts/types"
import { apiRequest } from "@/lib/api/client"

// Asks the workspace's model with one declared request. The workspace pays for each one.
export function runArtifactModelCall({
  artifactId,
  key,
  text,
  versionId,
}: {
  artifactId: string
  key: string
  text: string
  versionId: string
}) {
  return apiRequest<ArtifactModelResult>(`/artifacts/${encodeURIComponent(artifactId)}/model`, {
    body: { key, text, version_id: versionId },
    method: "POST",
  })
}
