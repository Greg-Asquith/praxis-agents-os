// apps/web/src/features/knowledge/api/running-container-imports.ts

import { useEffect } from "react"
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query"

import { knowledgeQueryKeys } from "@/features/knowledge/api/list-documents"
import { finishedContainerImportJobIds } from "@/features/knowledge/components/integration-folder-import-model"
import type { KbRunningContainerImport } from "@/features/knowledge/types"
import {
  notificationsQueryKeys,
  notificationsQueryOptions,
} from "@/features/notifications/api/list-notifications"

const FINISH_CHECK_INTERVAL_MS = 5_000
const FINISH_CHECK_LIMIT = 20

function runningContainerImportsQueryOptions() {
  return queryOptions({
    queryKey: knowledgeQueryKeys.containerImports(),
    // Held only in this cache: the server keeps no list, so a reload starts empty.
    queryFn: ({ client, queryKey }) =>
      client.getQueryData<KbRunningContainerImport[]>(queryKey) ?? [],
    staleTime: Infinity,
    gcTime: Infinity,
  })
}

// Lists the folder imports still running, and drops each one when its notification arrives.
export function useRunningContainerImports(): KbRunningContainerImport[] {
  const queryClient = useQueryClient()
  const { data: running = [] } = useQuery(runningContainerImportsQueryOptions())
  const { data: notifications } = useQuery({
    ...notificationsQueryOptions(FINISH_CHECK_LIMIT),
    enabled: running.length > 0,
    refetchInterval: running.length > 0 ? FINISH_CHECK_INTERVAL_MS : false,
  })

  useEffect(() => {
    const finished = finishedContainerImportJobIds(running, notifications?.items ?? [])
    if (finished.size === 0) {
      return
    }
    queryClient.setQueryData<KbRunningContainerImport[]>(
      knowledgeQueryKeys.containerImports(),
      (current = []) => current.filter((item) => !finished.has(item.jobId))
    )
    void queryClient.invalidateQueries({ queryKey: knowledgeQueryKeys.lists() })
    void queryClient.invalidateQueries({ queryKey: notificationsQueryKeys.unreadCount() })
  }, [notifications, queryClient, running])

  return running
}
