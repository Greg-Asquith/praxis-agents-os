// apps/web/src/features/artifacts/components/artifacts-table.tsx

import { useState } from "react"
import { Link } from "@tanstack/react-router"
import { ExternalLinkIcon, FileCode2Icon } from "lucide-react"

import {
  ACTIVATABLE_ROW_CLASS_NAME,
  handleRowKeyDown,
  stopRowClick,
} from "@/components/data-table/row-activation"
import { Button } from "@/components/ui/button"
import { EmptyState } from "@/components/ui/empty-state"
import { PaginationControls } from "@/components/ui/pagination-controls"
import { ResponsiveList, ResponsiveListItem } from "@/components/ui/responsive-list"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { createArtifactViewUrl } from "@/features/artifacts/api/create-view-url"
import { ArtifactBadges } from "@/features/artifacts/components/artifact-badges"
import { ArtifactTypeTile } from "@/features/artifacts/components/artifact-type-tile"
import { artifactTypeLabel } from "@/features/artifacts/format"
import type { PlatformArtifactSummary } from "@/features/artifacts/types"
import { getErrorMessage } from "@/lib/api/errors"
import { formatCompactDate, formatDateTime, pluralize, relativeDateTime } from "@/lib/format"
import { openSignedResource } from "@/lib/open-signed-resource"

// The review list of shared artifacts for a super admin, in the server's fixed order.
export function ArtifactsTable({
  artifacts,
  isChangingView,
  limit,
  offset,
  onOpenArtifact,
  onPageChange,
  total,
}: {
  artifacts: PlatformArtifactSummary[]
  isChangingView: boolean
  limit: number
  offset: number
  onOpenArtifact: (artifact: PlatformArtifactSummary) => void
  onPageChange: (offset: number) => void
  total: number
}) {
  const [error, setError] = useState<string | null>(null)

  async function openInNewTab(artifact: PlatformArtifactSummary) {
    setError(null)
    try {
      await openSignedResource(async () => {
        const grant = await createArtifactViewUrl(artifact.id, artifact.current_version_id)
        return grant.url
      })
    } catch (openError) {
      setError(getErrorMessage(openError))
    }
  }

  if (artifacts.length === 0 && total === 0) {
    return (
      <EmptyState
        description="Publish a workspace artifact to make it available in every workspace."
        icon={<FileCode2Icon className="size-5" />}
        size="compact"
        title="No shared artifacts"
      />
    )
  }

  return (
    <div aria-busy={isChangingView} className="flex max-w-full min-w-0 flex-col gap-3">
      {error ? <p className="text-destructive text-sm">{error}</p> : null}
      <ResponsiveList className={isChangingView ? "opacity-60" : undefined}>
        {artifacts.map((artifact) => (
          <ResponsiveListItem key={artifact.id}>
            <div className="flex min-w-0 flex-col gap-3">
              <ArtifactNameCell artifact={artifact} size="sm" />
              <p className="text-muted-foreground text-xs">
                {artifact.version_count} {pluralize(artifact.version_count, "version")} · Updated{" "}
                {relativeDateTime(artifact.updated_at)}
              </p>
              <div className="grid grid-cols-2 gap-2">
                <Button
                  onClick={() => {
                    onOpenArtifact(artifact)
                  }}
                  size="sm"
                  type="button"
                  variant="outline"
                >
                  Details
                </Button>
                {artifact.is_published ? (
                  <Button
                    onClick={() => {
                      void openInNewTab(artifact)
                    }}
                    size="sm"
                    type="button"
                    variant="outline"
                  >
                    <ExternalLinkIcon data-icon="inline-start" />
                    Open
                  </Button>
                ) : null}
              </div>
            </div>
          </ResponsiveListItem>
        ))}
      </ResponsiveList>
      <div className="hidden max-w-full min-w-0 overflow-hidden md:block">
        <Table className="max-w-full table-fixed">
          <TableHeader>
            <TableRow>
              <TableHead className="w-auto max-w-0">Artifact</TableHead>
              <TableHead className="w-28">Versions</TableHead>
              <TableHead className="w-32">Updated</TableHead>
              <TableHead className="w-14">
                <span className="sr-only">Actions</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody className={isChangingView ? "opacity-60" : undefined}>
            {artifacts.map((artifact) => {
              const open = () => {
                onOpenArtifact(artifact)
              }
              return (
                <TableRow
                  aria-label={`Open details for ${artifact.title}`}
                  className={ACTIVATABLE_ROW_CLASS_NAME}
                  key={artifact.id}
                  onClick={open}
                  onKeyDown={(event) => {
                    handleRowKeyDown(event, open)
                  }}
                  tabIndex={0}
                >
                  <TableCell className="w-auto max-w-0">
                    <ArtifactNameCell artifact={artifact} />
                  </TableCell>
                  <TableCell className="text-muted-foreground w-28">
                    {artifact.version_count}
                  </TableCell>
                  <TableCell
                    className="text-muted-foreground w-32"
                    title={formatDateTime(artifact.updated_at)}
                  >
                    {formatCompactDate(artifact.updated_at)}
                  </TableCell>
                  <TableCell className="w-14 text-right" onClick={stopRowClick}>
                    {artifact.is_published ? (
                      <Button
                        aria-label={`Open ${artifact.title}`}
                        onClick={() => {
                          void openInNewTab(artifact)
                        }}
                        size="icon-sm"
                        type="button"
                        variant="ghost"
                      >
                        <ExternalLinkIcon />
                      </Button>
                    ) : null}
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </div>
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

function ArtifactNameCell({
  artifact,
  size = "md",
}: {
  artifact: PlatformArtifactSummary
  size?: "sm" | "md"
}) {
  return (
    <div className="flex max-w-full min-w-0 items-center gap-3">
      <ArtifactTypeTile size={size} type={artifact.artifact_type} />
      <div className="min-w-0 flex-1">
        <div className="flex min-w-0 items-center gap-2">
          <Link
            className="truncate font-medium hover:underline"
            onClick={stopRowClick}
            params={{ artifactId: artifact.id }}
            search={{ platform: true }}
            to="/artifacts/$artifactId"
          >
            {artifact.title}
          </Link>
          <ArtifactBadges artifact={artifact} />
        </div>
        <p className="text-muted-foreground truncate text-xs">
          {artifactTypeLabel(artifact.artifact_type)}
        </p>
      </div>
    </div>
  )
}
