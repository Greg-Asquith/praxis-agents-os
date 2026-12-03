// apps/web/src/features/knowledge/routes/knowledge-route.tsx

import { useState, useTransition } from "react"
import { useNavigate, useSearch } from "@tanstack/react-router"
import { useQuery, useSuspenseQueries, useSuspenseQuery } from "@tanstack/react-query"
import { FolderSyncIcon, LoaderCircleIcon } from "lucide-react"

import { DebouncedSearchInput } from "@/components/forms/debounced-search-input"
import { ScopeFilterMenu } from "@/components/forms/scope-filter-menu"
import { PageHeader } from "@/components/shell/page-header"
import { Button } from "@/components/ui/button"
import { PaginationControls } from "@/components/ui/pagination-controls"
import { currentUserQueryOptions } from "@/features/auth/api/get-current-user"
import { documentsQueryOptions } from "@/features/knowledge/api/list-documents"
import { syncedContainersQueryOptions } from "@/features/knowledge/api/list-synced-containers"
import { platformDocumentsQueryOptions } from "@/features/knowledge/api/platform-list-documents"
import { useRunningContainerImports } from "@/features/knowledge/api/running-container-imports"
import { AddDocumentMenu } from "@/features/knowledge/components/add-document-menu"
import { DocumentsTable } from "@/features/knowledge/components/documents-table"
import { runningContainerImportsLabel } from "@/features/knowledge/components/integration-folder-import-model"
import { KnowledgeSearchPanel } from "@/features/knowledge/components/knowledge-search-panel"
import { SyncedFoldersDialog } from "@/features/knowledge/components/synced-folders-dialog"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"
import { canEditWorkspace } from "@/features/workspaces/permissions"

const PAGE_SIZE = 25

export function KnowledgeRoute() {
  const { workspace } = useActiveWorkspace()
  const { data: user } = useSuspenseQuery(currentUserQueryOptions())
  const search = useSearch({ from: "/app/knowledge" })
  const navigate = useNavigate()
  const [isChangingView, startTransition] = useTransition()
  const scope = search.scope ?? "all"
  const platformManagement = scope === "platform" && user.is_super_admin
  const canWrite = canEditWorkspace(workspace.current_user_role)
  const canAdd = scope === "platform" ? platformManagement : canWrite
  const query = search.q ?? ""
  const offset = ((search.page ?? 1) - 1) * PAGE_SIZE
  const params = { limit: PAGE_SIZE, offset }
  const importingLabel = runningContainerImportsLabel(useRunningContainerImports())
  const [syncedFoldersOpen, setSyncedFoldersOpen] = useState(false)
  const { data: syncedContainers } = useQuery({
    ...syncedContainersQueryOptions(),
    enabled: !platformManagement,
  })
  const hasSyncedFolders = !platformManagement && (syncedContainers?.items.length ?? 0) > 0
  const [{ data }] = useSuspenseQueries({
    queries: [
      platformManagement
        ? platformDocumentsQueryOptions(params)
        : documentsQueryOptions(
            {
              ...params,
              ...(scope !== "all" ? { scope } : {}),
              ...(query ? { search: query } : {}),
            },
            { importing: importingLabel !== null }
          ),
    ],
  })
  const addAction = canAdd ? <AddDocumentMenu platform={platformManagement} /> : undefined

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        actions={
          hasSyncedFolders || addAction ? (
            <div className="flex flex-wrap items-center gap-2">
              {hasSyncedFolders ? (
                <Button
                  onClick={() => {
                    setSyncedFoldersOpen(true)
                  }}
                  variant="outline"
                >
                  <FolderSyncIcon data-icon="inline-start" />
                  Synced Folders
                </Button>
              ) : null}
              {addAction}
            </div>
          ) : undefined
        }
        description="Knowledge your agents can search and cite."
        title="Knowledge Base"
      />
      <SyncedFoldersDialog
        canWrite={canWrite}
        onOpenChange={setSyncedFoldersOpen}
        open={syncedFoldersOpen}
      />
      <KnowledgeSearchPanel />
      <div className="flex flex-wrap items-center gap-3">
        {platformManagement ? null : (
          <DebouncedSearchInput
            ariaLabel="Filter documents by title"
            disabled={isChangingView}
            onChange={(nextQuery) => {
              startTransition(() => {
                void navigate({
                  to: "/knowledge",
                  search: {
                    ...(search.scope ? { scope: search.scope } : {}),
                    ...(nextQuery ? { q: nextQuery } : {}),
                  },
                })
              })
            }}
            placeholder="Filter by title"
            value={query}
          />
        )}
        <ScopeFilterMenu
          ariaLabel="Which knowledge to show"
          disabled={isChangingView}
          onChange={(value) => {
            startTransition(() => {
              void navigate({
                to: "/knowledge",
                search: {
                  ...(value === "all" ? {} : { scope: value }),
                  ...(query ? { q: query } : {}),
                },
              })
            })
          }}
          value={scope}
          workspaceName={workspace.name}
        />
      </div>
      {scope === "platform" ? (
        <p className="text-muted-foreground max-w-xl text-sm">
          {platformManagement
            ? "Review each document after processing, then publish it to every workspace."
            : "Shared knowledge is available in every workspace. Make a workspace copy for your own changes."}
        </p>
      ) : null}
      <div aria-busy={isChangingView} className="flex flex-col gap-3">
        {importingLabel ? (
          <p className="text-muted-foreground flex items-center gap-2 text-sm" role="status">
            <LoaderCircleIcon
              aria-hidden
              className="size-4 animate-spin motion-reduce:animate-none"
            />
            {importingLabel}
          </p>
        ) : null}
        <DocumentsTable
          canWrite={canWrite}
          documents={data.documents}
          emptyAction={addAction}
          platform={scope === "platform"}
          query={platformManagement ? "" : query}
        />
        <PaginationControls
          ariaLabel="Documents pagination"
          disabled={isChangingView}
          limit={PAGE_SIZE}
          offset={offset}
          total={data.total}
          onPageChange={(nextOffset) => {
            startTransition(() => {
              void navigate({
                to: "/knowledge",
                search: { ...search, page: Math.floor(nextOffset / PAGE_SIZE) + 1 },
              })
            })
          }}
        />
      </div>
    </div>
  )
}
