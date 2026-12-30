// apps/web/src/features/artifacts/components/artifact-card.tsx

import { Link } from "@tanstack/react-router"

import { ArtifactBadges } from "@/features/artifacts/components/artifact-badges"
import { ArtifactCardPreview } from "@/features/artifacts/components/artifact-card-preview"
import { ArtifactTypeIcon } from "@/features/artifacts/components/artifact-type-tile"
import { artifactTypeLabel } from "@/features/artifacts/format"
import type { ArtifactSummary } from "@/features/artifacts/types"
import { useNearViewport } from "@/hooks/use-near-viewport"
import { formatDateTime, relativeDateTime } from "@/lib/format"

export function ArtifactCard({ artifact }: { artifact: ArtifactSummary }) {
  // A preview loads once its card is within a screen of view.
  const { isNear, ref } = useNearViewport<HTMLLIElement>()
  return (
    <li className="min-w-0" ref={ref}>
      {/* The link is the title, stretched over the card, so a link in the preview isn't inside it. */}
      <article className="group bg-card hover:border-foreground/25 has-[a:focus-visible]:border-ring has-[a:focus-visible]:ring-ring/50 relative flex flex-col overflow-hidden rounded-lg border transition-[border-color,box-shadow] hover:shadow-sm has-[a:focus-visible]:ring-3">
        <div className="bg-muted/40 relative aspect-16/10 overflow-hidden border-b">
          {isNear ? <ArtifactCardPreview artifact={artifact} /> : null}
        </div>
        <div className="flex min-w-0 flex-col gap-1 px-3 py-2.5">
          <div className="flex min-w-0 items-center gap-2">
            <h2 className="truncate text-sm font-medium" title={artifact.title}>
              <Link
                className="outline-none after:absolute after:inset-0"
                params={{ artifactId: artifact.id }}
                to="/artifacts/$artifactId"
              >
                {artifact.title}
              </Link>
            </h2>
            <ArtifactBadges artifact={artifact} />
          </div>
          <p className="text-muted-foreground flex min-w-0 items-center gap-1.5 text-xs">
            <ArtifactTypeIcon className="size-3.5 shrink-0" type={artifact.artifact_type} />
            <span className="truncate" title={formatDateTime(artifact.updated_at)}>
              {artifactTypeLabel(artifact.artifact_type)} · Updated{" "}
              {relativeDateTime(artifact.updated_at)}
            </span>
          </p>
        </div>
      </article>
    </li>
  )
}
