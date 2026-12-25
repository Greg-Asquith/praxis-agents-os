// apps/web/src/features/artifacts/api/read-widget-data.ts

import { apiRequest } from "@/lib/api/client"
import type { WidgetData, WidgetDataRequest } from "@/lib/widgets"

export function readWidgetData({
  artifactId,
  key,
  option,
  refresh = false,
  versionId,
}: WidgetDataRequest & {
  artifactId: string
  versionId: string
}) {
  return apiRequest<WidgetData>(`/home/widgets/${encodeURIComponent(artifactId)}/data`, {
    body: { key, option, refresh, version_id: versionId },
    method: "POST",
  })
}
