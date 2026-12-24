// apps/web/src/features/artifacts/api/read-widget-data.ts

import { apiRequest } from "@/lib/api/client"
import type { WidgetData } from "@/lib/widgets"

export function readWidgetData({
  artifactId,
  key,
  versionId,
}: {
  artifactId: string
  key: string
  versionId: string
}) {
  return apiRequest<WidgetData>(`/home/widgets/${encodeURIComponent(artifactId)}/data`, {
    body: { key, version_id: versionId },
    method: "POST",
  })
}
