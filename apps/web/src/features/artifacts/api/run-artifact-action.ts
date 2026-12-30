// apps/web/src/features/artifacts/api/run-artifact-action.ts

import type { ArtifactActionResult } from "@/features/artifacts/types"
import { apiRequest } from "@/lib/api/client"
import type { WidgetInputValue } from "@/lib/widgets"

// Asks for one declared change. The same requestId never starts a second run.
export function runArtifactAction({
  artifactId,
  key,
  requestId,
  values,
  versionId,
}: {
  artifactId: string
  key: string
  requestId: string
  values: Record<string, WidgetInputValue>
  versionId: string
}) {
  return apiRequest<ArtifactActionResult>(`/artifacts/${encodeURIComponent(artifactId)}/actions`, {
    body: { key, request_id: requestId, values, version_id: versionId },
    method: "POST",
  })
}
