// apps/web/src/features/integrations/active-context.ts

import { formatIntegrationResourceValue } from "@/features/integrations/format"
import type {
  ActiveContextSelectionValue,
  DefaultContextTarget,
  IntegrationContextGroup,
  IntegrationProvider,
  IntegrationResource,
} from "@/features/integrations/types"
import { titleCaseToken } from "@/lib/format"

export const MAX_ACTIVE_CONTEXT_TARGETS = 10

export function activeContextSelectionKey(value: DefaultContextTarget) {
  if (value.type === "personal_provider") {
    return personalProviderSelectionKey(value.provider_key)
  }
  return value.type === "context_group"
    ? contextGroupSelectionKey(value.context_group_id)
    : resourceSelectionKey(value.integration_resource_id)
}

export function contextGroupSelectionKey(id: string) {
  return `group:${id}`
}

export function resourceSelectionKey(id: string) {
  return `resource:${id}`
}

export function personalProviderSelectionKey(providerKey: string) {
  return `provider:${providerKey}`
}

export function isActiveContextTarget(
  value: DefaultContextTarget
): value is ActiveContextSelectionValue {
  return value.type !== "personal_provider"
}

// Enabled, still present, and on a connection that works.
export function isSelectableContextResource(resource: IntegrationResource) {
  return (
    resource.enabled &&
    resource.availability === "available" &&
    (resource.connection_status === undefined ||
      resource.connection_status === "active" ||
      resource.connection_status === "degraded")
  )
}

export function activeContextSelectionFromKey(
  key: string,
  contextGroups: IntegrationContextGroup[],
  resources: IntegrationResource[]
): ActiveContextSelectionValue | undefined {
  const group = contextGroups.find((item) => contextGroupSelectionKey(item.id) === key)
  if (group) {
    return { context_group_id: group.id, type: "context_group" }
  }
  const resource = resources.find((item) => resourceSelectionKey(item.id) === key)
  if (resource) {
    return { integration_resource_id: resource.id, type: "resource" }
  }
  return undefined
}

export function providerDisplayName(providerKey: string, providers: IntegrationProvider[] = []) {
  return (
    providers.find((provider) => provider.provider_key === providerKey)?.display_name ??
    titleCaseToken(providerKey, "Provider")
  )
}

export function activeContextSelectionLabel(
  value: DefaultContextTarget,
  contextGroups: IntegrationContextGroup[],
  resources: IntegrationResource[],
  providers: IntegrationProvider[] = []
) {
  if (value.type === "personal_provider") {
    return `Each Person's ${providerDisplayName(value.provider_key, providers)}`
  }
  if (value.type === "context_group") {
    return (
      contextGroups.find((group) => group.id === value.context_group_id)?.name ??
      "Context unavailable"
    )
  }
  const resource = resources.find((item) => item.id === value.integration_resource_id)
  return resource
    ? formatIntegrationResourceValue(resource.provider_key, resource.display_name)
    : "Context unavailable"
}

export function activeContextTargetsKey(values: DefaultContextTarget[]) {
  return values.map(activeContextSelectionKey).toSorted().join("|")
}

export function activeContextTargetsLabel(
  values: DefaultContextTarget[],
  contextGroups: IntegrationContextGroup[],
  resources: IntegrationResource[],
  providers: IntegrationProvider[] = []
) {
  const first = values[0]
  if (!first) {
    return "None"
  }
  const firstLabel = activeContextSelectionLabel(first, contextGroups, resources, providers)
  return values.length === 1 ? firstLabel : `${firstLabel} +${String(values.length - 1)} more`
}

export function toggleActiveContextTarget(
  values: DefaultContextTarget[],
  target: DefaultContextTarget
) {
  const targetKey = activeContextSelectionKey(target)
  const selected = values.some((value) => activeContextSelectionKey(value) === targetKey)
  if (selected) {
    return values.filter((value) => activeContextSelectionKey(value) !== targetKey)
  }
  return values.length < MAX_ACTIVE_CONTEXT_TARGETS ? [...values, target] : values
}

/**
 * Turns a conversation selection into a workspace default. A team default can't name one
 * person's account, so a personal account becomes its provider there.
 */
export function workspaceDefaultTargetsFromSelection(
  selection: ActiveContextSelectionValue[],
  resources: IntegrationResource[],
  isPersonalWorkspace: boolean
): DefaultContextTarget[] {
  if (isPersonalWorkspace) {
    return selection
  }
  const targets = new Map<string, DefaultContextTarget>()
  for (const value of selection) {
    const resource =
      value.type === "resource"
        ? resources.find((item) => item.id === value.integration_resource_id)
        : undefined
    const target: DefaultContextTarget =
      resource?.connection_owner_scope === "user" && resource.provider_key
        ? { provider_key: resource.provider_key, type: "personal_provider" }
        : value
    targets.set(activeContextSelectionKey(target), target)
  }
  return [...targets.values()]
}
