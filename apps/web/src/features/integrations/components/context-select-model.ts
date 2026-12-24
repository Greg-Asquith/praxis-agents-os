// apps/web/src/features/integrations/components/context-select-model.ts

import {
  contextGroupSelectionKey,
  personalProviderSelectionKey,
  resourceSelectionKey,
} from "@/features/integrations/active-context"
import { formatIntegrationResourceValue } from "@/features/integrations/format"
import type {
  IntegrationContextGroup,
  IntegrationProvider,
  IntegrationResource,
} from "@/features/integrations/types"
import { titleCaseToken } from "@/lib/format"

// Above this many options the picker adds search and shortens long sections.
export const CONTEXT_SEARCH_THRESHOLD = 8
export const CONTEXT_SECTION_PREVIEW = 5

type ContextOptionItem = {
  detail: string
  key: string
  label: string
  personal: boolean
  // Set on everything except context groups.
  providerKey?: string
  // Shown in place of `detail` where the section doesn't already name the provider.
  providerLabel?: string
  searchText: string
}

type ContextOptionSection = {
  id: string
  items: ContextOptionItem[]
  label: string
  providerKey?: string
}

/** Groups what the picker offers: context groups, then resources by provider, then providers. */
export function buildContextOptionSections({
  contextGroups,
  personalProviders,
  resources,
}: {
  contextGroups: IntegrationContextGroup[]
  personalProviders: IntegrationProvider[]
  resources: IntegrationResource[]
}): ContextOptionSection[] {
  const sections: ContextOptionSection[] = []
  if (contextGroups.length > 0) {
    sections.push({
      id: "groups",
      items: contextGroups
        .map((group) => ({
          detail:
            group.members.length === 1 ? "1 resource" : `${String(group.members.length)} resources`,
          key: contextGroupSelectionKey(group.id),
          label: group.name,
          personal: false,
          searchText: group.name.toLocaleLowerCase(),
        }))
        .toSorted(byLabel),
      label: "Context Groups",
    })
  }
  const byProvider = new Map<string, ContextOptionItem[]>()
  for (const resource of resources) {
    const providerKey = resource.provider_key ?? "other"
    const providerLabel = titleCaseToken(providerKey, "Provider")
    const label = formatIntegrationResourceValue(resource.provider_key, resource.display_name)
    const detail = resource.connection_label ?? ""
    const items = byProvider.get(providerKey) ?? []
    items.push({
      detail,
      key: resourceSelectionKey(resource.id),
      label,
      personal: resource.connection_owner_scope === "user",
      providerKey,
      providerLabel,
      searchText: `${label} ${providerLabel} ${detail}`.toLocaleLowerCase(),
    })
    byProvider.set(providerKey, items)
  }
  sections.push(
    ...[...byProvider.entries()]
      .map(([providerKey, items]) => ({
        id: `provider:${providerKey}`,
        items: items.toSorted(byLabel),
        label: titleCaseToken(providerKey, "Provider"),
        providerKey,
      }))
      .toSorted(byLabel)
  )
  if (personalProviders.length > 0) {
    sections.push({
      id: "personal",
      items: personalProviders.map((provider) => ({
        detail: "Each person's own account",
        key: personalProviderSelectionKey(provider.provider_key),
        label: provider.display_name,
        personal: false,
        providerKey: provider.provider_key,
        searchText: provider.display_name.toLocaleLowerCase(),
      })),
      label: "Personal Accounts",
    })
  }
  return sections
}

/** Keeps the options that contain every word of the search, and drops emptied sections. */
export function filterContextOptionSections(sections: ContextOptionSection[], search: string) {
  const words = search.toLocaleLowerCase().split(/\s+/).filter(Boolean)
  if (words.length === 0) {
    return sections
  }
  return sections.flatMap((section) => {
    const items = section.items.filter((item) =>
      words.every((word) => item.searchText.includes(word))
    )
    return items.length > 0 ? [{ ...section, items }] : []
  })
}

/** Moves the options already chosen when the picker opened into their own first section. */
export function pinContextOptions(sections: ContextOptionSection[], pinnedKeys: Set<string>) {
  const pinned: ContextOptionItem[] = []
  const rest = sections.flatMap((section) => {
    const items = section.items.filter((item) => {
      if (pinnedKeys.has(item.key)) {
        pinned.push(item)
        return false
      }
      return true
    })
    return items.length > 0 ? [{ ...section, items }] : []
  })
  return pinned.length > 0 ? [{ id: "selected", items: pinned, label: "Selected" }, ...rest] : rest
}

function byLabel(first: { label: string }, second: { label: string }) {
  return first.label.localeCompare(second.label)
}
