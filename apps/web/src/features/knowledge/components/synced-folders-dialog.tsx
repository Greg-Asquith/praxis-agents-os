// apps/web/src/features/knowledge/components/synced-folders-dialog.tsx

import { useState } from "react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import {
  ArrowLeftIcon,
  FolderSyncIcon,
  MoreHorizontalIcon,
  RefreshCwIcon,
  UnlinkIcon,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { ProviderMark } from "@/features/integrations/components/provider-mark"
import { useCheckSyncedContainerMutation } from "@/features/knowledge/api/check-synced-container"
import { knowledgeQueryKeys } from "@/features/knowledge/api/list-documents"
import { syncedContainersQueryOptions } from "@/features/knowledge/api/list-synced-containers"
import { useStopSyncedContainerMutation } from "@/features/knowledge/api/stop-synced-container"
import {
  syncedContainerProblem,
  syncedContainersBeingChecked,
} from "@/features/knowledge/components/integration-folder-import-model"
import type { KbSyncedContainer } from "@/features/knowledge/types"
import { getErrorMessage } from "@/lib/api/errors"
import { formatDateTime } from "@/lib/format"

export function SyncedFoldersDialog({
  canWrite,
  onOpenChange,
  open,
}: {
  canWrite: boolean
  onOpenChange: (open: boolean) => void
  open: boolean
}) {
  const queryClient = useQueryClient()
  // The last check time of each folder when the person asked for a check.
  const [requested, setRequested] = useState<Record<string, string | null>>({})
  const [stopping, setStopping] = useState<KbSyncedContainer | null>(null)
  const [error, setError] = useState<string | null>(null)
  const checkMutation = useCheckSyncedContainerMutation()
  const stopMutation = useStopSyncedContainerMutation()
  const { data } = useQuery({
    ...syncedContainersQueryOptions(),
    enabled: open,
    // A check the person asked for updates the list when it finishes.
    refetchInterval: (query) =>
      syncedContainersBeingChecked(query.state.data?.items ?? [], requested).size > 0
        ? 5_000
        : false,
  })
  const containers = data?.items ?? []
  const checking = syncedContainersBeingChecked(containers, requested)

  async function checkNow(container: KbSyncedContainer) {
    setError(null)
    try {
      await checkMutation.mutateAsync(container.id)
      setRequested((current) => ({ ...current, [container.id]: container.last_checked_at }))
    } catch (mutationError) {
      setError(getErrorMessage(mutationError))
    }
  }

  async function stopSyncing() {
    if (!stopping) {
      return
    }
    setError(null)
    try {
      await stopMutation.mutateAsync(stopping.id)
      setStopping(null)
    } catch (mutationError) {
      setError(getErrorMessage(mutationError))
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(nextOpen) => {
        if (stopMutation.isPending) {
          return
        }
        if (!nextOpen && Object.keys(requested).length > 0) {
          // A check can have added documents while the dialog was open.
          void queryClient.invalidateQueries({ queryKey: knowledgeQueryKeys.lists() })
          setRequested({})
        }
        setError(null)
        setStopping(null)
        onOpenChange(nextOpen)
      }}
    >
      <DialogContent className="max-h-[calc(100dvh-2rem)] min-w-0 overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{stopping ? "Stop syncing this folder?" : "Synced Folders"}</DialogTitle>
          <DialogDescription>
            {stopping
              ? `New files in “${folderName(stopping)}” are no longer imported. Documents already in the Knowledge Base stay.`
              : "New files in these folders are imported automatically."}
          </DialogDescription>
        </DialogHeader>
        {error ? <p className="text-destructive text-sm">{error}</p> : null}
        {stopping ? (
          <div className="flex items-center justify-between gap-2">
            <Button
              className="-ml-2"
              disabled={stopMutation.isPending}
              onClick={() => {
                setError(null)
                setStopping(null)
              }}
              variant="ghost"
            >
              <ArrowLeftIcon data-icon="inline-start" />
              Back
            </Button>
            <Button
              disabled={stopMutation.isPending}
              onClick={() => void stopSyncing()}
              variant="destructive"
            >
              <UnlinkIcon data-icon="inline-start" />
              {stopMutation.isPending ? "Stopping…" : "Stop Syncing"}
            </Button>
          </div>
        ) : containers.length === 0 ? (
          <p className="text-muted-foreground text-sm">No folders are syncing.</p>
        ) : (
          <ul className="flex min-w-0 flex-col gap-4">
            {containers.map((container) => (
              <SyncedFolderRow
                canWrite={canWrite}
                container={container}
                isChecking={checking.has(container.id)}
                key={container.id}
                onCheckNow={() => void checkNow(container)}
                onStop={() => {
                  setError(null)
                  setStopping(container)
                }}
              />
            ))}
          </ul>
        )}
      </DialogContent>
    </Dialog>
  )
}

function folderName(container: KbSyncedContainer) {
  return container.title ?? "Folder"
}

function SyncedFolderRow({
  canWrite,
  container,
  isChecking,
  onCheckNow,
  onStop,
}: {
  canWrite: boolean
  container: KbSyncedContainer
  isChecking: boolean
  onCheckNow: () => void
  onStop: () => void
}) {
  const problem = syncedContainerProblem(container.last_status)
  const details = [
    container.resource_name,
    container.recursive ? "Subfolders included" : null,
    container.is_private ? "Private" : "Shared with the workspace",
    isChecking ? "Checking…" : `Checked ${formatDateTime(container.last_checked_at)}`,
  ].filter((detail) => detail !== null)

  return (
    <li className="flex min-w-0 items-start gap-3">
      {container.provider_key ? (
        <ProviderMark providerKey={container.provider_key} />
      ) : (
        <FolderSyncIcon aria-hidden className="text-muted-foreground size-5 shrink-0" />
      )}
      <div className="grid min-w-0 flex-1 gap-0.5">
        <div className="flex min-w-0 items-center gap-2">
          <p className="min-w-0 truncate text-sm font-medium">{folderName(container)}</p>
          {problem ? <Badge variant={problem.variant}>{problem.label}</Badge> : null}
        </div>
        <p className="text-muted-foreground text-xs">{details.join(" · ")}</p>
        {problem ? <p className="text-muted-foreground text-xs">{problem.help}</p> : null}
      </div>
      <DropdownMenu>
        <DropdownMenuTrigger
          render={
            <Button
              aria-label={`Actions for ${folderName(container)}`}
              size="icon-sm"
              variant="ghost"
            />
          }
        >
          <MoreHorizontalIcon />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          {canWrite ? (
            <DropdownMenuItem disabled={isChecking} onClick={onCheckNow}>
              <RefreshCwIcon data-icon="inline-start" />
              Check Now
            </DropdownMenuItem>
          ) : null}
          <DropdownMenuItem onClick={onStop} variant="destructive">
            <UnlinkIcon data-icon="inline-start" />
            Stop Syncing
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </li>
  )
}
