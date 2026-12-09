// apps/web/src/features/integrations/api/reuse-key.ts

import { useMutation, useQueryClient } from "@tanstack/react-query"

import { integrationsQueryKeys } from "@/features/integrations/api/query-keys"
import type { IntegrationConnection } from "@/features/integrations/types"
import { apiRequest } from "@/lib/api/client"

async function reuseKey(sourceConnectionId: string) {
  return apiRequest<IntegrationConnection>("/integrations/connections/reuse-key", {
    body: { source_connection_id: sourceConnectionId },
    method: "POST",
  })
}

export function useReuseKeyMutation() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: reuseKey,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: integrationsQueryKeys.workspace() })
    },
  })
}
