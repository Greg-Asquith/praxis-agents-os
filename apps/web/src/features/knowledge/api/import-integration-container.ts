// apps/web/src/features/knowledge/api/import-integration-container.ts

import { useMutation, useQueryClient } from "@tanstack/react-query"

import { knowledgeQueryKeys } from "@/features/knowledge/api/list-documents"
import type {
  KbIntegrationContainerImportQueued,
  KbIntegrationContainerImportRequest,
  KbRunningContainerImport,
} from "@/features/knowledge/types"
import { apiRequest } from "@/lib/api/client"

export function useImportIntegrationContainerMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: KbIntegrationContainerImportRequest) =>
      apiRequest<KbIntegrationContainerImportQueued>("/kb/documents/from-integration-container", {
        body: payload,
        method: "POST",
      }),
    onSuccess: (queued, payload) => {
      queryClient.setQueryData<KbRunningContainerImport[]>(
        knowledgeQueryKeys.containerImports(),
        (running = []) => [
          ...running.filter((item) => item.jobId !== queued.job_id),
          { jobId: queued.job_id, title: payload.title },
        ]
      )
      if (payload.keep_in_sync) {
        void queryClient.invalidateQueries({ queryKey: knowledgeQueryKeys.syncedContainers() })
      }
    },
  })
}
