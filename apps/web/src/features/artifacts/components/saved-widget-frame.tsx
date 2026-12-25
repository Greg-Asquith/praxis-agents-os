// apps/web/src/features/artifacts/components/saved-widget-frame.tsx

import { WidgetFrame } from "@/components/html/widget-frame"
import { artifactViewUrlQueryOptions } from "@/features/artifacts/api/create-view-url"
import { readWidgetData } from "@/features/artifacts/api/read-widget-data"
import type { WidgetReadStatus, WidgetRefresh, WidgetSettings } from "@/lib/widgets"

// Shows one saved version of a widget, with its latest data.
export function SavedWidgetFrame({
  artifactId,
  fill = false,
  onRead,
  refresh,
  settings,
  title,
  versionId,
}: {
  artifactId: string
  fill?: boolean
  onRead?: (status: WidgetReadStatus) => void
  refresh?: WidgetRefresh
  settings: WidgetSettings
  title: string
  versionId: string
}) {
  return (
    <WidgetFrame
      fill={fill}
      key={versionId}
      onRead={onRead}
      readData={(request) => readWidgetData({ ...request, artifactId, versionId })}
      refresh={refresh}
      settings={settings}
      title={title}
      viewUrlQuery={artifactViewUrlQueryOptions(artifactId, versionId)}
    />
  )
}
