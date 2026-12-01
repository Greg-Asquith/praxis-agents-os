// apps/web/src/features/knowledge/components/integration-source-list.tsx

import type { ReactNode } from "react"
import { ChevronRightIcon, FileTextIcon, FolderIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import type { IntegrationBrowseCrumb } from "@/features/knowledge/components/integration-browse-model"
import type { KbIntegrationSourceSearchResult } from "@/features/knowledge/types"
import { cn } from "@/lib/utils"

export const SOURCE_ROW_CLASS =
  "hover:bg-muted focus-visible:bg-muted flex min-h-11 min-w-0 flex-1 cursor-pointer items-center gap-3 rounded-lg px-2.5 py-2 text-left outline-none disabled:cursor-default disabled:opacity-60"

export function IntegrationSourceList({
  className,
  isPending,
  items,
  onImportContainer,
  onOpen,
  onPreview,
}: {
  className?: string
  isPending: boolean
  items: readonly KbIntegrationSourceSearchResult[]
  onImportContainer?: (item: KbIntegrationSourceSearchResult) => void
  // Without this, items that can be browsed into are listed as plain sources.
  onOpen?: (item: KbIntegrationSourceSearchResult) => void
  onPreview: (item: KbIntegrationSourceSearchResult) => void
}) {
  return (
    <ul className={cn("-mx-2.5 flex min-w-0 flex-col gap-0.5 overflow-y-auto", className)}>
      {items.map((item) => {
        const opens = item.browsable && onOpen !== undefined
        const Icon = opens ? FolderIcon : FileTextIcon
        return (
          <li className="flex min-w-0 items-center gap-1" key={item.external_id}>
            <button
              className={SOURCE_ROW_CLASS}
              disabled={isPending || (!opens && !item.importable)}
              onClick={() => {
                if (opens) {
                  onOpen(item)
                } else {
                  onPreview(item)
                }
              }}
              type="button"
            >
              <Icon aria-hidden className="text-muted-foreground size-4 shrink-0" />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium">{item.title}</span>
                {item.subtitle ? (
                  <span className="text-muted-foreground block truncate text-xs">
                    {item.subtitle}
                  </span>
                ) : null}
              </span>
              {opens ? (
                <ChevronRightIcon aria-hidden className="text-muted-foreground size-3.5 shrink-0" />
              ) : null}
            </button>
            {opens && item.importable ? (
              <Button
                className="shrink-0"
                disabled={isPending}
                onClick={() => {
                  onPreview(item)
                }}
                size="sm"
                type="button"
                variant="ghost"
              >
                Import
              </Button>
            ) : null}
            {opens && onImportContainer !== undefined ? (
              <Button
                className="shrink-0"
                disabled={isPending}
                onClick={() => {
                  onImportContainer(item)
                }}
                size="sm"
                type="button"
                variant="ghost"
              >
                Import Folder
              </Button>
            ) : null}
          </li>
        )
      })}
    </ul>
  )
}

export function IntegrationSourceListSkeleton() {
  return (
    <div aria-label="Loading sources" className="flex flex-col gap-4 py-3">
      <Skeleton className="h-5 w-2/3" />
      <Skeleton className="h-5 w-1/2" />
      <Skeleton className="h-5 w-3/5" />
    </div>
  )
}

export function IntegrationSourceBrowser({
  hasMore,
  hiddenCount,
  isError,
  isLoading,
  isLoadingMore,
  isPending,
  items,
  locationSwitcher,
  onGoTo,
  onImportContainer,
  onLoadMore,
  onOpen,
  onPreview,
  path,
  rootTitle,
}: {
  hasMore: boolean
  hiddenCount: number
  isError: boolean
  isLoading: boolean
  isLoadingMore: boolean
  isPending: boolean
  items: readonly KbIntegrationSourceSearchResult[]
  locationSwitcher?: ReactNode
  onGoTo: (depth: number) => void
  onImportContainer: (item: KbIntegrationSourceSearchResult) => void
  onLoadMore: () => void
  onOpen: (item: KbIntegrationSourceSearchResult) => void
  onPreview: (item: KbIntegrationSourceSearchResult) => void
  path: readonly IntegrationBrowseCrumb[]
  rootTitle: string
}) {
  const crumbs = [
    { depth: 0, key: "root", title: rootTitle },
    ...path.map((crumb, index) => ({
      depth: index + 1,
      key: JSON.stringify(crumb.reference),
      title: crumb.title,
    })),
  ]
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <nav aria-label="Location">
        <ol className="flex min-h-7 min-w-0 flex-wrap items-center gap-1 text-sm">
          {crumbs.map(({ depth, key, title }) => (
            <li className="flex min-w-0 items-center gap-1" key={key}>
              {depth > 0 ? (
                <ChevronRightIcon aria-hidden className="text-muted-foreground size-3.5 shrink-0" />
              ) : null}
              {depth === crumbs.length - 1 ? (
                <span aria-current="location" className="truncate font-medium">
                  {title}
                </span>
              ) : (
                <button
                  className="text-muted-foreground hover:text-foreground focus-visible:ring-ring/50 cursor-pointer truncate rounded-sm outline-none focus-visible:ring-3 disabled:cursor-default"
                  disabled={isPending}
                  onClick={() => {
                    onGoTo(depth)
                  }}
                  type="button"
                >
                  {title}
                </button>
              )}
              {depth === 0 ? locationSwitcher : null}
            </li>
          ))}
        </ol>
      </nav>

      {isLoading ? (
        <IntegrationSourceListSkeleton />
      ) : items.length > 0 ? (
        <IntegrationSourceList
          className="max-h-80"
          isPending={isPending}
          items={items}
          onImportContainer={onImportContainer}
          onOpen={onOpen}
          onPreview={onPreview}
        />
      ) : isError ? null : (
        <p className="text-muted-foreground py-10 text-center text-sm">
          {hasMore ? "Nothing to import so far." : "Nothing to import here."}
        </p>
      )}

      {hiddenCount > 0 || hasMore ? (
        <div className="flex items-center justify-between gap-3">
          <p className="text-muted-foreground text-xs">
            {hiddenCount === 0
              ? null
              : hiddenCount === 1
                ? "1 item here can’t be imported, so it isn’t shown."
                : `${String(hiddenCount)} items here can’t be imported, so they aren’t shown.`}
          </p>
          {hasMore ? (
            <Button
              className="-mr-2.5"
              disabled={isPending || isLoadingMore}
              onClick={onLoadMore}
              size="sm"
              type="button"
              variant="ghost"
            >
              {isLoadingMore ? "Loading…" : "Load More"}
            </Button>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
