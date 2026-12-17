// apps/web/src/features/integrations/components/selected-context-list.tsx

import { Layers3Icon, XIcon } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  activeContextSelectionKey,
  isSelectableContextResource,
  providerDisplayName,
} from "@/features/integrations/active-context"
import { ProviderMark } from "@/features/integrations/components/provider-mark"
import type { ContextPickerOptions } from "@/features/integrations/components/use-context-picker-options"
import { formatIntegrationResourceValue } from "@/features/integrations/format"
import type { DefaultContextTarget } from "@/features/integrations/types"
import { pluralize } from "@/lib/format"
import { cn } from "@/lib/utils"

export function SelectedContextList<T extends DefaultContextTarget>({
  onChange,
  options,
  targets,
}: {
  onChange: ((targets: T[]) => void) | undefined
  options: ContextPickerOptions
  targets: T[]
}) {
  if (targets.length === 0) {
    return <p className="text-muted-foreground text-sm">Nothing selected.</p>
  }
  return (
    <ul className="divide-y rounded-md border sm:max-w-xl">
      {targets.map((target) => {
        const key = activeContextSelectionKey(target)
        const row = selectedContextRow(target, options)
        return (
          <li className="flex min-h-11 items-center gap-2.5 px-3 py-2" key={key}>
            {row.providerKey ? (
              <ProviderMark className="shrink-0" providerKey={row.providerKey} />
            ) : (
              <Layers3Icon className="text-muted-foreground size-4 shrink-0" />
            )}
            <span className="flex min-w-0 flex-1 flex-col">
              <span className="flex min-w-0 items-center gap-1.5 text-sm">
                <span className="truncate">{row.name}</span>
                {row.badge ? <Badge variant="secondary">{row.badge}</Badge> : null}
              </span>
              <span
                className={cn(
                  "truncate text-xs",
                  row.unavailable ? "text-warning-text" : "text-muted-foreground"
                )}
              >
                {row.detail}
              </span>
            </span>
            {onChange ? (
              <Button
                aria-label={`Remove ${row.name}`}
                onClick={() => {
                  onChange(targets.filter((item) => activeContextSelectionKey(item) !== key))
                }}
                size="icon-xs"
                type="button"
                variant="ghost"
              >
                <XIcon />
              </Button>
            ) : null}
          </li>
        )
      })}
    </ul>
  )
}

function selectedContextRow(target: DefaultContextTarget, options: ContextPickerOptions) {
  if (target.type === "personal_provider") {
    return {
      badge: "Each Person's Own",
      detail: "Uses each person's own connected account",
      name: providerDisplayName(target.provider_key, options.providers),
      providerKey: target.provider_key,
      unavailable: false,
    }
  }
  if (target.type === "context_group") {
    const group = options.contextGroups.find((item) => item.id === target.context_group_id)
    const count = group?.members.length ?? 0
    return {
      badge: null,
      detail: group
        ? `Context Group · ${String(count)} ${pluralize(count, "resource")}`
        : "No longer available",
      name: group?.name ?? "Deleted context group",
      providerKey: null,
      unavailable: !group,
    }
  }
  const resource = options.resources.find((item) => item.id === target.integration_resource_id)
  if (!resource) {
    return {
      badge: null,
      detail: "No longer available",
      name: "Removed account",
      providerKey: null,
      unavailable: true,
    }
  }
  const providerKey = resource.provider_key ?? "other"
  const usable = isSelectableContextResource(resource)
  return {
    badge: resource.connection_owner_scope === "user" ? "Personal" : null,
    detail: usable
      ? [providerDisplayName(providerKey, options.providers), resource.connection_label]
          .filter(Boolean)
          .join(" · ")
      : "Not available right now. Check it on the Integrations page.",
    name: formatIntegrationResourceValue(resource.provider_key, resource.display_name),
    providerKey,
    unavailable: !usable,
  }
}
