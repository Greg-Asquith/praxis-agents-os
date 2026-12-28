// apps/web/src/features/artifacts/components/artifact-card-preview.tsx

import { useQuery } from "@tanstack/react-query"

import { MarkdownContent } from "@/components/markdown/markdown-content"
import { MermaidDiagram } from "@/components/mermaid/mermaid-diagram"
import { artifactViewUrlQueryOptions } from "@/features/artifacts/api/create-view-url"
import { artifactQueryOptions } from "@/features/artifacts/api/get-artifact"
import { artifactVersionContentQueryOptions } from "@/features/artifacts/api/get-artifact-version-content"
import { ArtifactTypeIcon } from "@/features/artifacts/components/artifact-type-tile"
import { CsvTable } from "@/features/artifacts/components/csv-table"
import type { ArtifactSummary, ArtifactType } from "@/features/artifacts/types"
import { ProviderMark } from "@/features/integrations/components/provider-mark"
import { cn } from "@/lib/utils"
import type { WidgetSize } from "@/lib/widgets"

// A card shows the start of a long document, which keeps a page of cards quick to draw.
const DOCUMENT_PREVIEW_CHARACTERS = 4000
const TABLE_PREVIEW_ROWS = 12

// Draws at a multiple of the card's width, then shrinks to fit, so a card shows a small page.
const SHRUNK_CLASS = {
  half: "h-[200%] w-[200%] origin-top-left scale-50",
  quarter: "h-[400%] w-[400%] origin-top-left scale-25",
}

type PreviewSource = Pick<ArtifactSummary, "artifact_type" | "current_version_id" | "id" | "title">

// A still picture of the current version for a gallery card. Nothing in it runs or takes a click.
export function ArtifactCardPreview({ artifact }: { artifact: PreviewSource }) {
  const type = artifact.artifact_type
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 select-none" inert>
      {type === "html" ? (
        <StillFrame artifact={artifact} />
      ) : type === "widget" ? (
        <WidgetStandIn artifact={artifact} />
      ) : (
        <ContentPreview artifact={artifact} />
      )}
    </div>
  )
}

// An empty sandbox runs no script, so nothing in a card moves or asks for anything.
function StillFrame({ artifact }: { artifact: PreviewSource }) {
  const { data, isError } = useQuery(
    artifactViewUrlQueryOptions(artifact.id, artifact.current_version_id)
  )
  if (isError) return <PreviewPlaceholder type={artifact.artifact_type} />
  if (!data) return <PreviewPlaceholder pending type={artifact.artifact_type} />
  return (
    <iframe
      className={cn("block border-0 bg-white", SHRUNK_CLASS.quarter)}
      sandbox=""
      src={data.url}
      tabIndex={-1}
      title={`${artifact.title} preview`}
    />
  )
}

// The shape of each widget size, scaled to a card.
const WIDGET_TILE_CLASS = {
  small: "aspect-2/1 w-3/5",
  wide: "aspect-7/2 w-11/12",
  large: "aspect-16/9 w-11/12",
} satisfies Record<WidgetSize, string>

// A widget draws itself from live data, which it reads only on Home. A card shows its shape and
// what it reads in place of the widget.
function WidgetStandIn({ artifact }: { artifact: PreviewSource }) {
  const { data, isError } = useQuery(artifactQueryOptions(artifact.id))
  if (isError) return <PreviewPlaceholder type="widget" />
  if (!data) return <PreviewPlaceholder pending type="widget" />
  const settings = data.versions.find(
    (version) => version.id === data.current_version_id
  )?.live_settings
  const sources = settings?.sources ?? []
  const reads = new Set(
    sources.map((source) => source.provider_label ?? source.account_label ?? source.label)
  )
  const providerKeys = new Set(sources.flatMap((source) => source.provider_key ?? []))
  return (
    <div className="flex size-full items-center justify-center p-3">
      <div
        className={cn(
          "bg-card flex min-w-0 flex-col justify-center gap-1.5 rounded-lg border px-3 shadow-xs",
          WIDGET_TILE_CLASS[settings?.size ?? "small"]
        )}
      >
        {reads.size > 0 ? (
          <>
            {providerKeys.size > 0 ? (
              <div className="flex items-center gap-1.5">
                {[...providerKeys].slice(0, 4).map((providerKey) => (
                  <ProviderMark key={providerKey} providerKey={providerKey} />
                ))}
              </div>
            ) : (
              <ArtifactTypeIcon className="text-muted-foreground size-4" type="widget" />
            )}
            <p className="text-muted-foreground truncate text-xs">Reads {[...reads].join(", ")}</p>
          </>
        ) : (
          <>
            <ArtifactTypeIcon className="text-muted-foreground size-4" type="widget" />
            <p className="text-muted-foreground truncate text-xs">Shows data an agent saves</p>
          </>
        )}
      </div>
    </div>
  )
}

function ContentPreview({ artifact }: { artifact: PreviewSource }) {
  const type = artifact.artifact_type
  const { data, isError } = useQuery(
    artifactVersionContentQueryOptions(artifact.id, artifact.current_version_id)
  )
  if (isError) return <PreviewPlaceholder type={type} />
  if (!data) return <PreviewPlaceholder pending type={type} />
  if (type === "image-ref" && data.download_url) {
    return <img alt="" className="size-full object-cover" src={data.download_url} />
  }
  if (data.content === null) return <PreviewPlaceholder type={type} />
  if (type === "markdown") {
    return (
      <div className={cn("bg-background overflow-hidden p-6", SHRUNK_CLASS.half)}>
        <MarkdownContent content={data.content.slice(0, DOCUMENT_PREVIEW_CHARACTERS)} />
      </div>
    )
  }
  if (type === "csv") {
    return (
      <CsvTable
        className={cn("bg-background overflow-hidden", SHRUNK_CLASS.half)}
        content={data.content}
        maxRows={TABLE_PREVIEW_ROWS}
      />
    )
  }
  if (type === "mermaid") {
    return (
      <div className="bg-background flex size-full items-center justify-center overflow-hidden p-3 [&_svg]:max-h-full [&_svg]:max-w-full">
        <MermaidDiagram source={data.content} title={artifact.title} />
      </div>
    )
  }
  return <PreviewPlaceholder type={type} />
}

function PreviewPlaceholder({ pending = false, type }: { pending?: boolean; type: ArtifactType }) {
  return (
    <div
      className={cn(
        "text-muted-foreground/60 flex size-full items-center justify-center",
        pending && "animate-pulse"
      )}
    >
      <ArtifactTypeIcon className="size-8" type={type} />
    </div>
  )
}
