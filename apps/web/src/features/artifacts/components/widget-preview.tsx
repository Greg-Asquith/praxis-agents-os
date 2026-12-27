// apps/web/src/features/artifacts/components/widget-preview.tsx

import { useQuery } from "@tanstack/react-query"

import { WidgetSourceList } from "@/components/html/widget-source-list"
import { artifactQueryOptions } from "@/features/artifacts/api/get-artifact"
import { SavedWidgetFrame } from "@/features/artifacts/components/saved-widget-frame"
import type { WidgetSettings } from "@/lib/widgets"

const NO_WIDGET_SETTINGS: WidgetSettings = { size: "small", slots: [], sources: [], prompts: [] }

// One version of a widget at its size, with what it reads.
export function WidgetPreview({
  artifactId,
  title,
  versionId,
}: {
  artifactId: string
  title: string
  versionId: string
}) {
  const { data: artifact, isPending } = useQuery(artifactQueryOptions(artifactId))
  const version = artifact?.versions.find((item) => item.id === versionId)
  const settings = { ...NO_WIDGET_SETTINGS, ...version?.live_settings }
  return (
    <div className="grid min-w-0 gap-4">
      <div className="bg-muted/30 flex min-h-43 justify-center overflow-hidden rounded-lg border p-4">
        {isPending ? null : (
          <SavedWidgetFrame
            artifactId={artifactId}
            settings={settings}
            title={title}
            versionId={versionId}
          />
        )}
      </div>
      <WidgetSourceList sources={settings.sources} />
    </div>
  )
}
