// apps/web/src/features/artifacts/routes/artifacts-route.tsx

import { useTransition } from "react"
import { useNavigate, useSearch } from "@tanstack/react-router"
import { useSuspenseQuery } from "@tanstack/react-query"

import { DebouncedSearchInput } from "@/components/forms/debounced-search-input"
import { ScopeFilterMenu, type ContentScopeFilter } from "@/components/forms/scope-filter-menu"
import { PageHeader } from "@/components/shell/page-header"
import { FilterMenu } from "@/components/ui/filter-menu"
import { artifactsQueryOptions } from "@/features/artifacts/api/list-artifacts"
import { platformArtifactsQueryOptions } from "@/features/artifacts/api/platform-list-artifacts"
import { ArtifactsGallery } from "@/features/artifacts/components/artifacts-gallery"
import { ArtifactsTable } from "@/features/artifacts/components/artifacts-table"
import type { ArtifactsSearch } from "@/features/artifacts/search"
import type { ArtifactScopeFilter, ArtifactType } from "@/features/artifacts/types"
import { currentUserQueryOptions } from "@/features/auth/api/get-current-user"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"
import type { SearchPatch } from "@/lib/list-search"

// Fills rows of two, three, and four cards.
const PAGE_SIZE = 24

const KIND_OPTIONS = [
  { value: "all", label: "All Kinds" },
  { value: "html", label: "Pages" },
  { value: "markdown", label: "Documents" },
  { value: "mermaid", label: "Diagrams" },
  { value: "csv", label: "Tables" },
  { value: "image-ref", label: "Images" },
  { value: "widget", label: "Widgets" },
] satisfies { value: ArtifactType | "all"; label: string }[]

const SORT_OPTIONS = [
  { value: "recent", label: "Recently Updated", sort: "updated_at", direction: "desc" },
  { value: "oldest", label: "Oldest First", sort: "updated_at", direction: "asc" },
  { value: "title", label: "Title A to Z", sort: "title", direction: "asc" },
  { value: "title-reversed", label: "Title Z to A", sort: "title", direction: "desc" },
] as const

// Drops default values so the URL only carries state that differs from a fresh visit.
function normaliseSearch(next: SearchPatch<ArtifactsSearch>): ArtifactsSearch {
  return {
    ...(next.direction === "asc" ? { direction: next.direction } : {}),
    ...(next.kind ? { kind: next.kind } : {}),
    ...(next.page && next.page > 1 ? { page: next.page } : {}),
    ...(next.q ? { q: next.q } : {}),
    ...(next.scope ? { scope: next.scope } : {}),
    ...(next.sort && next.sort !== "updated_at" ? { sort: next.sort } : {}),
  }
}

function emptyStateCopy(scope: ArtifactScopeFilter, isFiltered: boolean) {
  if (isFiltered) {
    return {
      emptyDescription: "Try a different word or kind, or clear them to see everything.",
      emptyTitle: "No matching artifacts",
    }
  }
  if (scope !== "platform") return {}
  return {
    emptyDescription: "Artifacts shared with every workspace appear here.",
    emptyTitle: "No shared artifacts",
  }
}

export function ArtifactsRoute() {
  const { workspace } = useActiveWorkspace()
  const { data: user } = useSuspenseQuery(currentUserQueryOptions())
  const search = useSearch({ from: "/app/artifacts" })
  const navigate = useNavigate()
  const [isChangingView, startTransition] = useTransition()
  const scope: ArtifactScopeFilter = search.scope ?? "all"
  const page = search.page ?? 1
  const sort = search.sort ?? "updated_at"
  const direction = search.direction ?? "desc"
  const sortOption =
    SORT_OPTIONS.find((option) => option.sort === sort && option.direction === direction) ??
    SORT_OPTIONS[0]
  const platformManagement = scope === "platform" && user.is_super_admin

  function navigateTo(next: SearchPatch<ArtifactsSearch>) {
    startTransition(() => {
      void navigate({ to: "/artifacts", search: normaliseSearch(next) })
    })
  }

  function updateScope(value: ContentScopeFilter) {
    navigateTo({ ...search, page: undefined, scope: value === "all" ? undefined : value })
  }

  const view = {
    isChangingView,
    limit: PAGE_SIZE,
    offset: (page - 1) * PAGE_SIZE,
    onPageChange: (nextOffset: number) => {
      navigateTo({ ...search, page: Math.floor(nextOffset / PAGE_SIZE) + 1 })
    },
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        description="Reports, pages, and other durable work your agents create, with every version kept."
        title="Artifacts"
      />
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        {platformManagement ? null : (
          <DebouncedSearchInput
            ariaLabel="Search artifacts"
            disabled={isChangingView}
            onChange={(nextQuery) => {
              navigateTo({ ...search, page: undefined, q: nextQuery })
            }}
            placeholder="Search artifacts"
            value={search.q ?? ""}
          />
        )}
        <ScopeFilterMenu
          ariaLabel="Which artifacts to show"
          disabled={isChangingView}
          onChange={updateScope}
          value={scope}
          workspaceName={workspace.name}
        />
        {platformManagement ? null : (
          <>
            <FilterMenu
              ariaLabel="Which kind of artifact to show"
              disabled={isChangingView}
              label="Kind"
              onChange={(kind) => {
                navigateTo({ ...search, kind: kind === "all" ? undefined : kind, page: undefined })
              }}
              options={KIND_OPTIONS}
              value={search.kind ?? "all"}
            />
            <FilterMenu
              ariaLabel="How to sort artifacts"
              className="sm:ml-auto"
              disabled={isChangingView}
              label="Sort"
              onChange={(choice) => {
                const chosen = SORT_OPTIONS.find((option) => option.value === choice)
                navigateTo({
                  ...search,
                  direction: chosen?.direction,
                  page: undefined,
                  sort: chosen?.sort,
                })
              }}
              options={SORT_OPTIONS}
              value={sortOption.value}
            />
          </>
        )}
      </div>
      {scope === "platform" ? (
        <p className="text-muted-foreground max-w-xl text-sm">
          {platformManagement
            ? "Shared artifacts are available in every workspace. Withdrawn artifacts stay listed here until you publish or delete them."
            : "Shared artifacts are available in every workspace. Workspace editors can edit them for everyone or make a workspace copy."}
        </p>
      ) : null}
      {platformManagement ? (
        <ManagementList {...view} />
      ) : (
        <WorkspaceGallery {...view} scope={scope} search={search} />
      )}
    </div>
  )
}

type ListView = {
  isChangingView: boolean
  limit: number
  offset: number
  onPageChange: (offset: number) => void
}

function WorkspaceGallery({
  scope,
  search,
  ...view
}: ListView & { scope: ArtifactScopeFilter; search: ArtifactsSearch }) {
  const { data } = useSuspenseQuery(
    artifactsQueryOptions({
      limit: view.limit,
      offset: view.offset,
      sortBy: search.sort ?? "updated_at",
      sortDirection: search.direction ?? "desc",
      ...(search.kind ? { artifactType: search.kind } : {}),
      ...(search.q ? { search: search.q } : {}),
      ...(scope === "all" ? {} : { scope }),
    })
  )
  return (
    <ArtifactsGallery
      artifacts={data.items}
      total={data.total}
      {...view}
      {...emptyStateCopy(scope, Boolean(search.q ?? search.kind))}
    />
  )
}

// A table suits review work: the list includes withdrawn and unpublished rows.
function ManagementList(view: ListView) {
  const navigate = useNavigate()
  const { data } = useSuspenseQuery(
    platformArtifactsQueryOptions({ limit: view.limit, offset: view.offset })
  )
  return (
    <ArtifactsTable
      artifacts={data.items}
      onOpenArtifact={(artifact) => {
        void navigate({
          to: "/artifacts/$artifactId",
          params: { artifactId: artifact.id },
          search: { platform: true },
        })
      }}
      total={data.total}
      {...view}
    />
  )
}
