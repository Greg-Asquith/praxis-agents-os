// apps/web/src/features/knowledge/api/check-synced-container.ts

import { useMutation } from "@tanstack/react-query"

import type { KbIntegrationContainerImportQueued } from "@/features/knowledge/types"
import { apiRequest } from "@/lib/api/client"

export function useCheckSyncedContainerMutation() {
  return useMutation({
    mutationFn: (syncedContainerId: string) =>
      apiRequest<KbIntegrationContainerImportQueued>(
        `/kb/synced-containers/${syncedContainerId}/sync`,
        { method: "POST" }
      ),
  })
}
