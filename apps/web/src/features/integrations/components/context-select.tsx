// apps/web/src/features/integrations/components/context-select.tsx

import { useId, useRef, useState, type ReactNode } from "react"
import { Link } from "@tanstack/react-router"
import { ChevronDownIcon, Layers3Icon, SearchIcon, Settings2Icon } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import {
  Popover,
  PopoverContent,
  PopoverDescription,
  PopoverHeader,
  PopoverTitle,
  PopoverTrigger,
} from "@/components/ui/popover"
import {
  activeContextSelectionFromKey,
  activeContextSelectionKey,
  activeContextTargetsLabel,
  isActiveContextTarget,
  isSelectableContextResource,
  MAX_ACTIVE_CONTEXT_TARGETS,
  personalProviderSelectionKey,
  toggleActiveContextTarget,
} from "@/features/integrations/active-context"
import {
  buildContextOptionSections,
  CONTEXT_SEARCH_THRESHOLD,
  CONTEXT_SECTION_PREVIEW,
  filterContextOptionSections,
  pinContextOptions,
} from "@/features/integrations/components/context-select-model"
import { ProviderMark } from "@/features/integrations/components/provider-mark"
import type {
  ActiveContextSelectionValue,
  DefaultContextTarget,
  IntegrationContextGroup,
  IntegrationProvider,
  IntegrationResource,
} from "@/features/integrations/types"
import { cn } from "@/lib/utils"

type ContextSelectProps = {
  compact?: boolean
  compactTitle?: string
  contextGroups: IntegrationContextGroup[]
  disabled?: boolean
  // Shown when nothing is selected.
  emptyLabel?: string
  // Shown at the foot of the open picker.
  footer?: ReactNode
  hasUnavailable?: boolean
  id?: string
  resources: IntegrationResource[]
  showManageIntegrations?: boolean
  showPersonalBadges?: boolean
}

export function ContextSelect({
  onChange,
  ...props
}: ContextSelectProps & {
  onChange: (value: ActiveContextSelectionValue[]) => void
  value: ActiveContextSelectionValue[]
}) {
  return (
    <DefaultContextSelect
      {...props}
      onChange={(targets) => {
        onChange(targets.filter(isActiveContextTarget))
      }}
    />
  )
}

/**
 * The picker for a saved default. With `personalProviders`, as in a team workspace default,
 * it lists those providers instead of individual person-owned accounts.
 */
export function DefaultContextSelect({
  compact = false,
  compactTitle = "Active context · applies to the next run in this conversation",
  contextGroups,
  disabled = false,
  emptyLabel = "No Active Context",
  footer,
  hasUnavailable = false,
  id,
  onChange,
  personalProviders,
  resources,
  showManageIntegrations = false,
  showPersonalBadges = false,
  value,
}: ContextSelectProps & {
  onChange: (value: DefaultContextTarget[]) => void
  personalProviders?: IntegrationProvider[] | undefined
  value: DefaultContextTarget[]
}) {
  const optionIdPrefix = useId()
  const searchRef = useRef<HTMLInputElement>(null)
  const [search, setSearch] = useState("")
  // The selection when the picker opened, so rows don't jump while they are ticked.
  const [pinnedKeys, setPinnedKeys] = useState(() => new Set<string>())
  const [expandedSections, setExpandedSections] = useState(() => new Set<string>())
  const enabledResources = resources.filter(
    (resource) =>
      isSelectableContextResource(resource) &&
      !(personalProviders && resource.connection_owner_scope === "user")
  )
  const providers = personalProviders ?? []
  const selectedKeys = new Set(value.map(activeContextSelectionKey))
  const sections = buildContextOptionSections({
    contextGroups,
    personalProviders: providers,
    resources: enabledResources,
  })
  const availableKeys = new Set(
    sections.flatMap((section) => section.items.map((item) => item.key))
  )
  const searchable = availableKeys.size > CONTEXT_SEARCH_THRESHOLD
  const searching = searchable && search.trim() !== ""
  const visibleSections = searching
    ? filterContextOptionSections(sections, search)
    : searchable
      ? pinContextOptions(sections, pinnedKeys)
      : sections
  const unavailableTargets = value.filter(
    (target) => !availableKeys.has(activeContextSelectionKey(target))
  )
  const selectionLabel = activeContextTargetsLabel(
    value,
    contextGroups,
    enabledResources,
    providers
  )
  const atLimit = value.length >= MAX_ACTIVE_CONTEXT_TARGETS

  function toggleTarget(key: string) {
    const provider = providers.find(
      (item) => personalProviderSelectionKey(item.provider_key) === key
    )
    const target: DefaultContextTarget | undefined = provider
      ? { provider_key: provider.provider_key, type: "personal_provider" }
      : activeContextSelectionFromKey(key, contextGroups, enabledResources)
    if (target) {
      onChange(toggleActiveContextTarget(value, target))
    }
  }

  function removeUnavailableTarget(target: DefaultContextTarget) {
    const targetKey = activeContextSelectionKey(target)
    onChange(value.filter((item) => activeContextSelectionKey(item) !== targetKey))
  }

  // Arrow keys walk from the search box down through the options.
  function moveFocus(event: React.KeyboardEvent<HTMLDivElement>) {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") {
      return
    }
    const stops = [
      ...event.currentTarget.querySelectorAll<HTMLElement>(
        '[data-context-search], [data-slot="checkbox"]:not([data-disabled])'
      ),
    ]
    const current = stops.findIndex((stop) => stop === document.activeElement)
    const next = stops[current + (event.key === "ArrowDown" ? 1 : -1)]
    if (next) {
      event.preventDefault()
      next.focus()
    }
  }

  return (
    <Popover
      onOpenChange={(open) => {
        if (open) {
          setSearch("")
          setPinnedKeys(selectedKeys)
          setExpandedSections(new Set())
        }
      }}
    >
      <PopoverTrigger
        render={
          <Button
            aria-label={compact ? `Active integration context: ${selectionLabel}` : undefined}
            className={cn(
              "justify-between font-normal",
              compact
                ? "hover:bg-muted max-w-72 gap-1.5 border-0 px-2 shadow-none focus-visible:border-transparent"
                : "w-full"
            )}
            disabled={disabled}
            id={id}
            size={compact ? "sm" : "default"}
            title={compact ? compactTitle : undefined}
            type="button"
            variant={compact ? "ghost" : "outline"}
          />
        }
      >
        <span className="flex min-w-0 items-center gap-1.5">
          {compact ? (
            <Layers3Icon className="text-muted-foreground" data-icon="inline-start" />
          ) : null}
          <span className="truncate">{value.length === 0 ? emptyLabel : selectionLabel}</span>
          {hasUnavailable || unavailableTargets.length > 0 ? (
            <span
              aria-label="Some active context resources are unavailable"
              className="bg-warning size-2 shrink-0 rounded-full"
            />
          ) : null}
        </span>
        <ChevronDownIcon className="text-muted-foreground" data-icon="inline-end" />
      </PopoverTrigger>
      <PopoverContent
        align={compact ? "start" : "end"}
        className="max-h-[min(var(--available-height),30rem)] w-[min(24rem,calc(100vw-1rem))] gap-0 overflow-hidden overscroll-contain p-0"
        onKeyDown={moveFocus}
        {...(searchable ? { initialFocus: searchRef } : {})}
      >
        {searchable ? (
          <div className="relative border-b">
            <PopoverTitle className="sr-only">Active context</PopoverTitle>
            <SearchIcon className="text-muted-foreground pointer-events-none absolute top-3 left-3 size-4" />
            <Input
              aria-label="Search accounts and groups"
              autoComplete="off"
              className="h-10 rounded-none border-0 bg-transparent pl-9 shadow-none focus-visible:ring-0 dark:bg-transparent"
              data-context-search=""
              onChange={(event) => {
                setSearch(event.target.value)
              }}
              placeholder="Search accounts and groups"
              ref={searchRef}
              value={search}
            />
          </div>
        ) : (
          <PopoverHeader className="border-b px-3 py-2.5">
            <PopoverTitle>Active context</PopoverTitle>
            <PopoverDescription>
              Choose up to {MAX_ACTIVE_CONTEXT_TARGETS} groups or resources for each run.
            </PopoverDescription>
          </PopoverHeader>
        )}
        <div className="min-h-0 flex-1 overflow-y-auto px-1.5 pb-1.5">
          {unavailableTargets.length > 0 && !searching ? (
            <ContextOptionSection label="Unavailable">
              {unavailableTargets.map((target) => (
                <ContextOption
                  checked
                  disabled={disabled}
                  id={`${optionIdPrefix}-${activeContextSelectionKey(target)}`}
                  key={activeContextSelectionKey(target)}
                  onToggle={() => {
                    removeUnavailableTarget(target)
                  }}
                >
                  <span className="text-muted-foreground truncate">
                    No longer available. Untick to remove.
                  </span>
                </ContextOption>
              ))}
            </ContextOptionSection>
          ) : null}
          {visibleSections.map((section) => {
            const collapsed =
              searchable &&
              !searching &&
              section.id !== "selected" &&
              section.items.length > CONTEXT_SECTION_PREVIEW + 1 &&
              !expandedSections.has(section.id)
            const items = collapsed
              ? section.items.slice(0, CONTEXT_SECTION_PREVIEW)
              : section.items
            // A provider's own section names it once, so its rows don't repeat it.
            const namesProvider = section.providerKey !== undefined
            return (
              <ContextOptionSection
                count={searchable && section.id !== "selected" ? section.items.length : undefined}
                key={section.id}
                label={section.label}
                providerKey={section.providerKey}
              >
                {items.map((item) => {
                  const detail = namesProvider ? item.detail : (item.providerLabel ?? item.detail)
                  return (
                    <ContextOption
                      checked={selectedKeys.has(item.key)}
                      disabled={disabled || (atLimit && !selectedKeys.has(item.key))}
                      id={`${optionIdPrefix}-${item.key}`}
                      key={item.key}
                      onToggle={() => {
                        toggleTarget(item.key)
                      }}
                    >
                      {namesProvider ? null : item.providerKey ? (
                        <ProviderMark className="shrink-0" providerKey={item.providerKey} />
                      ) : (
                        <Layers3Icon className="text-muted-foreground size-4 shrink-0" />
                      )}
                      <span className="min-w-0 flex-1 truncate" title={item.label}>
                        {item.label}
                      </span>
                      {showPersonalBadges && item.personal ? (
                        <Badge
                          className="h-auto shrink-0 px-1.5 py-0 text-[0.65rem]"
                          title="Only you can use this"
                          variant="secondary"
                        >
                          Personal
                        </Badge>
                      ) : null}
                      {detail ? (
                        <span className="text-muted-foreground max-w-[40%] shrink-0 truncate text-xs">
                          {detail}
                        </span>
                      ) : null}
                    </ContextOption>
                  )
                })}
                {collapsed ? (
                  <Button
                    className="text-muted-foreground justify-start px-2"
                    onClick={() => {
                      setExpandedSections(new Set([...expandedSections, section.id]))
                    }}
                    size="sm"
                    type="button"
                    variant="ghost"
                  >
                    Show All {section.items.length}
                  </Button>
                ) : null}
              </ContextOptionSection>
            )
          })}
          {visibleSections.length === 0 && (searching || unavailableTargets.length === 0) ? (
            <p className="text-muted-foreground px-2 py-6 text-center text-xs">
              {searching
                ? `Nothing matches "${search.trim()}".`
                : "No connected resources are ready yet."}
            </p>
          ) : null}
        </div>
        <div className="text-muted-foreground flex min-h-9 items-center justify-between gap-2 border-t px-3 py-1.5 text-xs">
          <span>
            {value.length} of {MAX_ACTIVE_CONTEXT_TARGETS} selected
            {atLimit ? ". Untick one to pick another." : ""}
          </span>
          {value.length > 0 ? (
            <Button
              disabled={disabled}
              onClick={() => {
                onChange([])
              }}
              size="xs"
              type="button"
              variant="ghost"
            >
              Clear
            </Button>
          ) : null}
        </div>
        {footer ? <div className="border-t p-1.5">{footer}</div> : null}
        {showManageIntegrations ? (
          <div className="border-t p-1.5">
            <Button
              className="w-full justify-start"
              render={<Link to="/integrations" />}
              size="sm"
              variant="ghost"
            >
              <Settings2Icon className="text-muted-foreground" data-icon="inline-start" />
              Manage Integrations
            </Button>
          </div>
        ) : null}
      </PopoverContent>
    </Popover>
  )
}

function ContextOptionSection({
  children,
  count,
  label,
  providerKey,
}: {
  children: React.ReactNode
  count?: number | undefined
  label: string
  providerKey?: string | undefined
}) {
  return (
    <section className="flex flex-col">
      <div className="bg-popover text-muted-foreground sticky top-0 z-10 flex items-center gap-1.5 px-2 pt-2.5 pb-1 text-xs font-medium">
        {providerKey ? <ProviderMark className="size-3.5" providerKey={providerKey} /> : null}
        <span className="flex-1 truncate">{label}</span>
        {count === undefined ? null : <span className="font-normal tabular-nums">{count}</span>}
      </div>
      {children}
    </section>
  )
}

function ContextOption({
  checked,
  children,
  disabled = false,
  id,
  onToggle,
}: {
  checked: boolean
  children: React.ReactNode
  disabled?: boolean
  id: string
  onToggle: () => void
}) {
  return (
    <label
      className={cn(
        "hover:bg-muted has-focus-visible:bg-muted flex h-8 cursor-pointer items-center gap-2 rounded-md px-2",
        disabled && "cursor-not-allowed opacity-50"
      )}
      htmlFor={id}
    >
      <Checkbox checked={checked} disabled={disabled} id={id} onCheckedChange={onToggle} />
      {children}
    </label>
  )
}
