// apps/web/src/features/knowledge/api/stop-synced-container.ts

import { useMutation, useQueryClient } from "@tanstack/react-query"

import { knowledgeQueryKeys } from "@/features/knowledge/api/list-documents"
import { apiRequestNoContent } from "@/lib/api/client"

export function useStopSyncedContainerMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (syncedContainerId: string) =>
      apiRequestNoContent(`/kb/synced-containers/${syncedContainerId}`, { method: "DELETE" }),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: knowledgeQueryKeys.syncedContainers() }),
  })
}
