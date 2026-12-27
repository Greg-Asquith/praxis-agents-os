// apps/web/src/features/artifacts/components/artifact-frame.tsx

import { WidgetFrame } from "@/components/html/widget-frame"
import { artifactViewUrlQueryOptions } from "@/features/artifacts/api/create-view-url"
import { readArtifactData } from "@/features/artifacts/api/read-artifact-data"
import type { LiveSettings } from "@/lib/widgets"

// Shows one version of an HTML Artifact that reads data, and answers its reads for the person
// looking at it.
export function ArtifactFrame({
  artifactId,
  className,
  settings,
  title,
  versionId,
}: {
  artifactId: string
  className?: string
  settings: LiveSettings
  title: string
  versionId: string
}) {
  return (
    <WidgetFrame
      className={className}
      fill
      key={versionId}
      kind="artifact"
      readData={(request) => readArtifactData({ ...request, artifactId, versionId })}
      settings={settings}
      title={title}
      viewUrlQuery={artifactViewUrlQueryOptions(artifactId, versionId)}
    />
  )
}
