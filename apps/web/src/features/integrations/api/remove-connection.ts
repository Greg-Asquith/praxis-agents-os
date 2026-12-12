// apps/web/src/features/integrations/api/remove-connection.ts

import { useMutation, useQueryClient } from "@tanstack/react-query"

import { integrationsQueryKeys } from "@/features/integrations/api/query-keys"
import { apiRequestNoContent } from "@/lib/api/client"

export function useRemoveConnectionMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (connectionId: string) =>
      apiRequestNoContent(`/integrations/connections/${connectionId}`, { method: "DELETE" }),
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: integrationsQueryKeys.connections() }),
  })
}
