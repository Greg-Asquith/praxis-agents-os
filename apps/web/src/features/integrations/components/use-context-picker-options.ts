// apps/web/src/features/integrations/components/use-context-picker-options.ts

import { useQuery } from "@tanstack/react-query"

import { contextGroupsQueryOptions } from "@/features/integrations/api/list-context-groups"
import { integrationResourcesQueryOptions } from "@/features/integrations/api/list-integration-resources"
import { integrationProvidersQueryOptions } from "@/features/integrations/api/list-providers"
import type {
  IntegrationContextGroup,
  IntegrationProvider,
  IntegrationResource,
} from "@/features/integrations/types"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"

export type ContextPickerOptions = {
  contextGroups: IntegrationContextGroup[]
  // Set in a team workspace, where a shared default names these instead of one person's account.
  personalProviders: IntegrationProvider[] | undefined
  providers: IntegrationProvider[]
  resources: IntegrationResource[]
}

/** Loads what a workspace or agent default can hold. */
export function useContextPickerOptions() {
  const { workspace } = useActiveWorkspace()
  const contextGroupsQuery = useQuery(contextGroupsQueryOptions())
  const resourcesQuery = useQuery(integrationResourcesQueryOptions())
  const providersQuery = useQuery(integrationProvidersQueryOptions())
  const options: ContextPickerOptions | undefined =
    contextGroupsQuery.data && resourcesQuery.data && providersQuery.data
      ? {
          contextGroups: contextGroupsQuery.data.items,
          personalProviders: workspace.is_personal
            ? undefined
            : providersQuery.data.filter(
                (provider) => provider.owner_scope === "user" && provider.configured
              ),
          providers: providersQuery.data,
          resources: resourcesQuery.data,
        }
      : undefined
  return {
    error: contextGroupsQuery.error ?? resourcesQuery.error ?? providersQuery.error,
    options,
  }
}
