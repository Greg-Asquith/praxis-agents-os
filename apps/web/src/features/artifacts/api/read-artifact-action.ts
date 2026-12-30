// apps/web/src/features/artifacts/api/read-artifact-action.ts

import type { ArtifactActionResult } from "@/features/artifacts/types"
import { apiRequest } from "@/lib/api/client"

// Reads how a change stands. Reading one that went through also clears the saved source answers.
export function readArtifactAction({ artifactId, runId }: { artifactId: string; runId: string }) {
  return apiRequest<ArtifactActionResult>(
    `/artifacts/${encodeURIComponent(artifactId)}/actions/${encodeURIComponent(runId)}`,
    { method: "POST" }
  )
}
