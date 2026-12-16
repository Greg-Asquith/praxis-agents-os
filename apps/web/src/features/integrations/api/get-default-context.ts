// apps/web/src/features/integrations/api/get-default-context.ts

import { queryOptions } from "@tanstack/react-query"

import { integrationsQueryKeys } from "@/features/integrations/api/query-keys"
import type { DefaultContextRead } from "@/features/integrations/types"
import { apiRequest } from "@/lib/api/client"

async function getDefaultContext(agentId: string | null) {
  const query = agentId ? `?${new URLSearchParams({ agent_id: agentId }).toString()}` : ""
  return apiRequest<DefaultContextRead>(`/integrations/context/default${query}`)
}

// With an agent, that agent's own default comes first.
export function defaultContextQueryOptions(agentId: string | null = null) {
  return queryOptions({
    queryKey: integrationsQueryKeys.defaultContext(agentId),
    queryFn: () => getDefaultContext(agentId),
    staleTime: 30_000,
  })
}
