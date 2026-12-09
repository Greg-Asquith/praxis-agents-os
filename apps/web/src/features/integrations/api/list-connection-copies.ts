// apps/web/src/features/integrations/api/list-connection-copies.ts

import { queryOptions, useQuery } from "@tanstack/react-query"

import { integrationsQueryKeys } from "@/features/integrations/api/query-keys"
import type { ConnectionCopy } from "@/features/integrations/types"
import { apiRequest } from "@/lib/api/client"

async function listConnectionCopies(connectionId: string) {
  return apiRequest<ConnectionCopy[]>(`/integrations/connections/${connectionId}/copies`)
}

function connectionCopiesQueryOptions(connectionId: string) {
  return queryOptions({
    queryKey: integrationsQueryKeys.copies(connectionId),
    queryFn: () => listConnectionCopies(connectionId),
    staleTime: 15_000,
  })
}

// Not suspense: the replacement form shows at once and the checkbox joins it when copies arrive.
export function useConnectionCopiesQuery(connectionId: string, { enabled }: { enabled: boolean }) {
  return useQuery({ ...connectionCopiesQueryOptions(connectionId), enabled })
}
