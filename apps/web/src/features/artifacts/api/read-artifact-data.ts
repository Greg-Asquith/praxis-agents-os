// apps/web/src/features/artifacts/api/read-artifact-data.ts

import { apiRequest } from "@/lib/api/client"
import type { WidgetData, WidgetDataRequest } from "@/lib/widgets"

// Reads one slot or source of an HTML Artifact, for the person who has it open.
export function readArtifactData({
  artifactId,
  key,
  option,
  refresh = false,
  values,
  versionId,
}: WidgetDataRequest & {
  artifactId: string
  versionId: string
}) {
  return apiRequest<WidgetData>(`/artifacts/${encodeURIComponent(artifactId)}/data`, {
    body: { key, option, refresh, values, version_id: versionId },
    method: "POST",
  })
}
