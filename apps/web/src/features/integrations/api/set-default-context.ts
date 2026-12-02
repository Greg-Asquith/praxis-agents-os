// apps/web/src/features/integrations/api/set-default-context.ts

import { useMutation, useQueryClient } from "@tanstack/react-query"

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

export function useSetWorkspaceDefaultContextMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: setWorkspaceDefaultContext,
    onSuccess: (response) => {
      queryClient.setQueryData(integrationsQueryKeys.defaultContext(), response)
    },
  })
}

export function useSetMemberDefaultContextMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: setMemberDefaultContext,
    onSuccess: (response) => {
      queryClient.setQueryData(integrationsQueryKeys.defaultContext(), response)
    },
  })
}
