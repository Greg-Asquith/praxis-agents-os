// apps/web/src/features/home/components/workspace-widgets.tsx

import { useId, useState } from "react"
import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { ChevronDownIcon, ChevronRightIcon } from "lucide-react"

import { DebouncedSearchInput } from "@/components/forms/debounced-search-input"
import { WidgetSourceList } from "@/components/html/widget-source-list"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { PaginationControls } from "@/components/ui/pagination-controls"
import { Skeleton } from "@/components/ui/skeleton"
import { artifactQueryOptions } from "@/features/artifacts/api/get-artifact"
import { artifactsQueryOptions } from "@/features/artifacts/api/list-artifacts"
import { WidgetPreview } from "@/features/artifacts/components/widget-preview"
import type { ArtifactSummary } from "@/features/artifacts/types"
import { WidgetHomeButton } from "@/features/home/components/widget-home-button"
import { useHomeWidgets } from "@/features/home/use-home-widgets"
import { relativeDateTime } from "@/lib/format"

const PAGE_SIZE = 20

// Every widget in the workspace, by name. One opens at a time, so only one frame ever runs here.
export function WorkspaceWidgets() {
  const [search, setSearch] = useState("")
  const [offset, setOffset] = useState(0)
  const [openId, setOpenId] = useState<string | null>(null)
  const { items: homeItems } = useHomeWidgets()
  const { data, isError, isPlaceholderData, refetch } = useQuery({
    ...artifactsQueryOptions({
      artifactType: "widget",
      limit: PAGE_SIZE,
      offset,
      scope: "workspace",
      ...(search ? { search } : {}),
    }),
    placeholderData: keepPreviousData,
  })
  const onHome = new Set(homeItems?.map((item) => item.artifact_id))
  const hasPages = data !== undefined && data.total > PAGE_SIZE

  return (
    <section className="flex min-h-0 flex-col gap-3">
      <div className="flex min-h-8 flex-wrap items-center justify-between gap-2">
        <h3 className="font-medium">From This Workspace</h3>
        {hasPages || search ? (
          <DebouncedSearchInput
            ariaLabel="Search this workspace's widgets"
            className="sm:w-56"
            onChange={(value) => {
              setSearch(value)
              setOffset(0)
              setOpenId(null)
            }}
            placeholder="Search widgets"
            value={search}
          />
        ) : null}
      </div>
      {isError && !data ? (
        <div className="flex flex-wrap items-center gap-2" role="alert">
          <p className="text-muted-foreground">This workspace&apos;s widgets couldn&apos;t load.</p>
          <Button
            onClick={() => {
              void refetch()
            }}
            size="sm"
            type="button"
            variant="outline"
          >
            Try Again
          </Button>
        </div>
      ) : null}
      {!data && !isError ? (
        <Skeleton aria-label="Loading widgets" className="h-24 rounded-lg" role="status" />
      ) : null}
      {data?.items.length === 0 ? (
        <p className="text-muted-foreground">
          {search
            ? `No widget matches "${search}".`
            : "Nobody has built a widget here yet. The first one shows up in this list."}
        </p>
      ) : null}
      {data?.items.length ? (
        <ul className="min-h-0 divide-y overflow-y-auto rounded-lg border">
          {data.items.map((widget) => (
            <WorkspaceWidgetRow
              isOnHome={onHome.has(widget.id)}
              isOpen={widget.id === openId}
              key={widget.id}
              onToggle={() => {
                setOpenId(widget.id === openId ? null : widget.id)
              }}
              widget={widget}
            />
          ))}
        </ul>
      ) : null}
      {hasPages ? (
        <PaginationControls
          ariaLabel="Widget pages"
          disabled={isPlaceholderData}
          limit={PAGE_SIZE}
          offset={offset}
          onPageChange={(next) => {
            setOffset(next)
            setOpenId(null)
          }}
          total={data.total}
        />
      ) : null}
    </section>
  )
}

function WorkspaceWidgetRow({
  isOnHome,
  isOpen,
  onToggle,
  widget,
}: {
  isOnHome: boolean
  isOpen: boolean
  onToggle: () => void
  widget: ArtifactSummary
}) {
  const panelId = useId()
  const Chevron = isOpen ? ChevronDownIcon : ChevronRightIcon
  return (
    <li>
      <button
        aria-controls={isOpen ? panelId : undefined}
        aria-expanded={isOpen}
        className="hover:bg-muted/60 focus-visible:ring-ring/50 flex w-full min-w-0 items-center gap-2 px-3 py-2.5 text-left outline-none focus-visible:ring-3 focus-visible:ring-inset"
        onClick={onToggle}
        type="button"
      >
        <Chevron aria-hidden="true" className="text-muted-foreground size-4 shrink-0" />
        <span className="min-w-0 flex-1 truncate font-medium" title={widget.title}>
          {widget.title}
        </span>
        {isOnHome ? <Badge variant="secondary">On Home</Badge> : null}
        <span className="text-muted-foreground shrink-0 text-xs">
          {relativeDateTime(widget.updated_at)}
        </span>
      </button>
      {isOpen ? (
        <div className="pt-1 pr-3 pb-3 pl-9" id={panelId}>
          <WorkspaceWidgetDetails artifactId={widget.id} />
        </div>
      ) : null}
    </li>
  )
}

// Adding a widget is the person's consent to what it reads, so the button waits for that list.
function WorkspaceWidgetDetails({ artifactId }: { artifactId: string }) {
  // Read again each time, so the list is never an older version's.
  const {
    data: artifact,
    isError,
    isFetchedAfterMount,
  } = useQuery({ ...artifactQueryOptions(artifactId), staleTime: 0 })
  if (isError) {
    return (
      <p className="text-muted-foreground" role="alert">
        This widget couldn&apos;t load. Close it and open it again.
      </p>
    )
  }
  if (!artifact || !isFetchedAfterMount) {
    return <Skeleton aria-label="Loading widget" className="h-43 rounded-lg" role="status" />
  }
  const versionId = artifact.current_version_id
  const sources = artifact.versions.find((item) => item.id === versionId)?.live_settings?.sources
  const homeButton = <WidgetHomeButton artifactId={artifactId} />
  // An account's data shows only on Home, so a preview here would be empty.
  if (sources?.length) {
    return <WidgetSourceList action={homeButton} sources={sources} />
  }
  return (
    <div className="grid min-w-0 gap-3">
      <WidgetPreview artifactId={artifactId} title={artifact.title} versionId={versionId} />
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <p className="text-muted-foreground text-xs">This widget reads no accounts.</p>
        {homeButton}
      </div>
    </div>
  )
}
