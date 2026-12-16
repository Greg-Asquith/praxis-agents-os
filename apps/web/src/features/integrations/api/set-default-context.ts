// apps/web/src/features/integrations/api/set-default-context.ts

import { useMutation, useQueryClient, type QueryClient } from "@tanstack/react-query"

import { integrationsQueryKeys } from "@/features/integrations/api/query-keys"
import type {
  ActiveContextTargets,
  DefaultContextRead,
  DefaultContextTargets,
} from "@/features/integrations/types"
import { apiRequest } from "@/lib/api/client"

async function setWorkspaceDefaultContext(targets: DefaultContextTargets) {
  return apiRequest<DefaultContextRead>("/integrations/context/default", {
    body: targets,
    method: "PUT",
  })
}

// `null` returns the caller to the workspace default.
async function setMemberDefaultContext(targets: ActiveContextTargets | null) {
  return apiRequest<DefaultContextRead>("/integrations/context/default/mine", {
    ...(targets ? { body: targets, method: "PUT" } : { method: "DELETE" }),
  })
}

// Agents without their own default show this one, so their cached reads are out of date too.
async function cacheDefaultContext(queryClient: QueryClient, response: DefaultContextRead) {
  queryClient.setQueryData(integrationsQueryKeys.defaultContext(null), response)
  await queryClient.invalidateQueries({
    predicate: (query) => query.queryKey.at(-1) !== null,
    queryKey: integrationsQueryKeys.defaultContexts(),
  })
}

export function useSetWorkspaceDefaultContextMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: setWorkspaceDefaultContext,
    onSuccess: (response) => cacheDefaultContext(queryClient, response),
  })
}

export function useSetMemberDefaultContextMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: setMemberDefaultContext,
    onSuccess: (response) => cacheDefaultContext(queryClient, response),
  })
}
