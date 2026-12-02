// apps/web/src/features/integrations/api/get-default-context.ts

import { queryOptions, useSuspenseQuery } from "@tanstack/react-query"

import { integrationsQueryKeys } from "@/features/integrations/api/query-keys"
import type { DefaultContextRead } from "@/features/integrations/types"
import { apiRequest } from "@/lib/api/client"

async function getDefaultContext() {
  return apiRequest<DefaultContextRead>("/integrations/context/default")
}

export function defaultContextQueryOptions() {
  return queryOptions({
    queryKey: integrationsQueryKeys.defaultContext(),
    queryFn: getDefaultContext,
    staleTime: 30_000,
  })
}

export function useDefaultContextQuery() {
  return useSuspenseQuery(defaultContextQueryOptions())
}
