// apps/web/src/features/artifacts/components/artifacts-gallery.tsx

import { FileCode2Icon } from "lucide-react"

import { EmptyState } from "@/components/ui/empty-state"
import { PaginationControls } from "@/components/ui/pagination-controls"
import { ArtifactCard } from "@/features/artifacts/components/artifact-card"
import type { ArtifactSummary } from "@/features/artifacts/types"
import { cn } from "@/lib/utils"

export function ArtifactsGallery({
  artifacts,
  emptyDescription = "Artifacts created by agents will appear here with their complete version history.",
  emptyTitle = "No artifacts yet",
  isChangingView,
  limit,
  offset,
  onPageChange,
  total,
}: {
  artifacts: ArtifactSummary[]
  emptyDescription?: string
  emptyTitle?: string
  isChangingView: boolean
  limit: number
  offset: number
  onPageChange: (offset: number) => void
  total: number
}) {
  if (artifacts.length === 0 && total === 0) {
    return (
      <EmptyState
        description={emptyDescription}
        icon={<FileCode2Icon className="size-5" />}
        size="compact"
        title={emptyTitle}
      />
    )
  }
  return (
    <div aria-busy={isChangingView} className="flex min-w-0 flex-col gap-4">
      <ul
        className={cn(
          "grid grid-cols-[repeat(auto-fill,minmax(15rem,1fr))] gap-4",
          isChangingView && "opacity-60"
        )}
      >
        {artifacts.map((artifact) => (
          <ArtifactCard artifact={artifact} key={artifact.id} />
        ))}
      </ul>
      <PaginationControls
        ariaLabel="Artifacts pagination"
        disabled={isChangingView}
        limit={limit}
        offset={offset}
        onPageChange={onPageChange}
        total={total}
      />
    </div>
  )
}
