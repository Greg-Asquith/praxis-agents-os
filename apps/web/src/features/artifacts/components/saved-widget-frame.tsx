// apps/web/src/features/artifacts/components/saved-widget-frame.tsx

import { WidgetFrame } from "@/components/html/widget-frame"
import { artifactViewUrlQueryOptions } from "@/features/artifacts/api/create-view-url"
import { readWidgetData } from "@/features/artifacts/api/read-widget-data"
import type { WidgetSettings } from "@/lib/widgets"

// Shows one saved version of a widget, with the latest data in its slots.
export function SavedWidgetFrame({
  artifactId,
  fill = false,
  settings,
  title,
  versionId,
}: {
  artifactId: string
  fill?: boolean
  settings: WidgetSettings
  title: string
  versionId: string
}) {
  return (
    <WidgetFrame
      fill={fill}
      key={versionId}
      readData={(key) => readWidgetData({ artifactId, key, versionId })}
      settings={settings}
      title={title}
      viewUrlQuery={artifactViewUrlQueryOptions(artifactId, versionId)}
    />
  )
}
