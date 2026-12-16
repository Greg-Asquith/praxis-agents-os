// apps/web/src/features/integrations/api/query-keys.ts

import { baseIntegrationQueryKeys } from "@/lib/integration-query-keys"

export const integrationsQueryKeys = {
  ...baseIntegrationQueryKeys,
  providers: () => [...baseIntegrationQueryKeys.workspace(), "providers"] as const,
  connections: () => [...baseIntegrationQueryKeys.workspace(), "connections"] as const,
  reusableKeys: (providerKey: string) =>
    [...baseIntegrationQueryKeys.workspace(), "reusable-keys", providerKey] as const,
  copies: (connectionId: string) =>
    [...baseIntegrationQueryKeys.detail(connectionId), "copies"] as const,
  resources: (connectionId: string) =>
    [...baseIntegrationQueryKeys.detail(connectionId), "resources"] as const,
  tableScopes: (connectionId: string) =>
    [...baseIntegrationQueryKeys.detail(connectionId), "table-scopes"] as const,
  resourceTables: (connectionId: string, resourceId: string) =>
    [...baseIntegrationQueryKeys.detail(connectionId), "resources", resourceId, "tables"] as const,
  enabledResources: () => [...baseIntegrationQueryKeys.workspace(), "enabled-resources"] as const,
  contextGroups: () => [...baseIntegrationQueryKeys.workspace(), "context-groups"] as const,
  defaultContexts: () => [...baseIntegrationQueryKeys.workspace(), "default-context"] as const,
  // `null` is the default without an agent chosen.
  defaultContext: (agentId: string | null) =>
    [...baseIntegrationQueryKeys.workspace(), "default-context", agentId] as const,
  activeContexts: () => [...baseIntegrationQueryKeys.workspace(), "active-context"] as const,
  activeContext: (conversationId: string) =>
    [...baseIntegrationQueryKeys.workspace(), "active-context", conversationId] as const,
}
