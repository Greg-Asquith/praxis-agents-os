// apps/web/src/features/artifacts/components/artifact-preview-frame.tsx

import { useQuery } from "@tanstack/react-query"

import { SignedHtmlFrame } from "@/components/html/signed-html-frame"
import { MarkdownContent } from "@/components/markdown/markdown-content"
import { MermaidDiagram } from "@/components/mermaid/mermaid-diagram"
import { HtmlContentFrame } from "@/components/tool-ui/html-content-frame"
import { artifactViewUrlQueryOptions } from "@/features/artifacts/api/create-view-url"
import { artifactQueryOptions } from "@/features/artifacts/api/get-artifact"
import { ArtifactFrame } from "@/features/artifacts/components/artifact-frame"
import { CsvTable } from "@/features/artifacts/components/csv-table"
import { WidgetPreview } from "@/features/artifacts/components/widget-preview"
import type { ArtifactContent, ArtifactType } from "@/features/artifacts/types"
import { cn } from "@/lib/utils"

export function ArtifactPreviewFrame({
  artifactId,
  artifactType,
  className,
  content,
  fill = false,
  management = false,
  title,
  versionId,
}: {
  artifactId: string
  artifactType: ArtifactType
  className?: string
  content: ArtifactContent
  // If true, takes the height its flex column parent has left. If false, keeps a card-sized height.
  fill?: boolean
  management?: boolean
  title: string
  versionId: string
}) {
  const box = cn("rounded-lg border", fill ? "min-h-0 flex-1" : "max-h-128", className)
  // Artifact content is rendered through typed, sandboxed paths. Never add raw HTML injection here.
  if (artifactType === "html" && content.content !== null) {
    // Drafts under review have no signed view, so they show without scripts.
    if (management) {
      return (
        <HtmlContentFrame
          className={cn("rounded-lg border", className)}
          html={content.content}
          maxHeight={512}
          title={title}
        />
      )
    }
    return (
      <HtmlPreview
        artifactId={artifactId}
        className={cn("w-full", fill ? "min-h-0 flex-1" : "h-80", className)}
        title={title}
        versionId={versionId}
      />
    )
  }
  if (artifactType === "widget") {
    return <WidgetPreview artifactId={artifactId} title={title} versionId={versionId} />
  }
  if (artifactType === "image-ref" && content.download_url) {
    return (
      <div className={cn("bg-muted/30 flex min-h-64 items-center justify-center p-3", box)}>
        <img
          alt={title}
          className={cn(
            "max-w-full rounded-md object-contain",
            fill ? "max-h-full min-h-0" : "max-h-128"
          )}
          src={content.download_url}
        />
      </div>
    )
  }
  if (artifactType === "markdown" && content.content !== null) {
    return (
      <div className={cn("overflow-auto p-4", box)}>
        <MarkdownContent className={cn(fill && "mx-auto max-w-3xl")} content={content.content} />
      </div>
    )
  }
  if (artifactType === "csv" && content.content !== null) {
    return <CsvTable className={box} content={content.content} />
  }
  if (artifactType === "mermaid" && content.content !== null) {
    return (
      <div className={cn("bg-background overflow-auto p-4", box)}>
        <MermaidDiagram source={content.content} title={title} />
      </div>
    )
  }
  return (
    <pre className={cn("bg-muted/30 overflow-auto p-4 font-mono text-xs whitespace-pre-wrap", box)}>
      {content.content ?? "Preview unavailable"}
    </pre>
  )
}

// A version that shows live data needs the frame that answers its reads. Any other is a plain page.
function HtmlPreview({
  artifactId,
  className,
  title,
  versionId,
}: {
  artifactId: string
  className: string
  title: string
  versionId: string
}) {
  const { data: artifact, isFetching, isPending } = useQuery(artifactQueryOptions(artifactId))
  const version = artifact?.versions.find((item) => item.id === versionId)
  // A version saved a moment ago isn't in the list yet, and its settings choose the frame.
  if (isPending || (!version && isFetching)) {
    return <div className={cn("bg-muted/30 animate-pulse rounded-lg border", className)} />
  }
  const settings = version?.live_settings
  if (settings) {
    return (
      <ArtifactFrame
        artifactId={artifactId}
        className={cn("bg-background flex-none rounded-lg border", className)}
        settings={settings}
        title={title}
        versionId={versionId}
      />
    )
  }
  return (
    <SignedHtmlFrame
      className={className}
      key={versionId}
      title={title}
      viewUrlQuery={artifactViewUrlQueryOptions(artifactId, versionId)}
    />
  )
}
