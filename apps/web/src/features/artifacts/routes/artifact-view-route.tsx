// apps/web/src/features/artifacts/routes/artifact-view-route.tsx

import { useSuspenseQuery } from "@tanstack/react-query"
import { Link, Navigate, useParams, useSearch } from "@tanstack/react-router"
import { ArrowLeftIcon } from "lucide-react"

import { buttonVariants } from "@/components/ui/button"
import { artifactQueryOptions } from "@/features/artifacts/api/get-artifact"
import { artifactVersionContentQueryOptions } from "@/features/artifacts/api/get-artifact-version-content"
import { ArtifactPreviewFrame } from "@/features/artifacts/components/artifact-preview-frame"
import { artifactTypeLabel, hasFullSizeView } from "@/features/artifacts/format"

// One artifact at the full size of the app's main area, under a slim title bar.
export function ArtifactViewRoute() {
  const { artifactId } = useParams({ from: "/app/artifacts/$artifactId/view" })
  const search = useSearch({ from: "/app/artifacts/$artifactId/view" })
  const { data: artifact } = useSuspenseQuery(artifactQueryOptions(artifactId))
  if (!hasFullSizeView(artifact.artifact_type)) {
    return <Navigate params={{ artifactId }} replace to="/artifacts/$artifactId" />
  }
  const version =
    artifact.versions.find((item) => item.id === search.version) ??
    artifact.versions.find((item) => item.id === artifact.current_version_id)
  const versionId = version?.id ?? artifact.current_version_id
  return (
    <div className="flex h-full flex-col">
      <header className="flex h-11 shrink-0 items-center gap-2 border-b px-3">
        <Link
          aria-label="Back to details"
          className={buttonVariants({ size: "icon-sm", variant: "ghost" })}
          params={{ artifactId }}
          to="/artifacts/$artifactId"
        >
          <ArrowLeftIcon />
        </Link>
        <h1 className="min-w-0 truncate text-sm font-medium" title={artifact.title}>
          {artifact.title}
        </h1>
        <span className="text-muted-foreground shrink-0 text-xs">
          {artifactTypeLabel(artifact.artifact_type)}
          {version && versionId !== artifact.current_version_id
            ? ` · Version ${String(version.revision_number)}`
            : null}
        </span>
      </header>
      <FullSizeArtifact
        artifactId={artifact.id}
        artifactType={artifact.artifact_type}
        key={versionId}
        title={artifact.title}
        versionId={versionId}
      />
    </div>
  )
}

function FullSizeArtifact({
  artifactId,
  artifactType,
  title,
  versionId,
}: Pick<
  Parameters<typeof ArtifactPreviewFrame>[0],
  "artifactId" | "artifactType" | "title" | "versionId"
>) {
  const { data: content } = useSuspenseQuery(
    artifactVersionContentQueryOptions(artifactId, versionId)
  )
  return (
    <ArtifactPreviewFrame
      artifactId={artifactId}
      artifactType={artifactType}
      className="rounded-none border-0"
      content={content}
      fill
      title={title}
      versionId={versionId}
    />
  )
}
