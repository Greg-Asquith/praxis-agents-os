// apps/web/src/features/integrations/api/list-reusable-keys.ts

import { queryOptions, useQuery } from "@tanstack/react-query"

import { integrationsQueryKeys } from "@/features/integrations/api/query-keys"
import type { ReusableKey } from "@/features/integrations/types"
import { apiRequest } from "@/lib/api/client"

async function listReusableKeys(providerKey: string) {
  return apiRequest<ReusableKey[]>("/integrations/connections/reusable-keys", {
    query: { provider_key: providerKey },
  })
}

function reusableKeysQueryOptions(providerKey: string) {
  return queryOptions({
    queryKey: integrationsQueryKeys.reusableKeys(providerKey),
    queryFn: () => listReusableKeys(providerKey),
    staleTime: 15_000,
  })
}

// Not suspense: the paste form shows at once and the keys join it when they arrive.
export function useReusableKeysQuery(providerKey: string, { enabled }: { enabled: boolean }) {
  return useQuery({ ...reusableKeysQueryOptions(providerKey), enabled })
}
