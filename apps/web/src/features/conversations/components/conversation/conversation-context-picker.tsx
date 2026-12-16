// apps/web/src/features/conversations/components/conversation/conversation-context-picker.tsx

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { Link } from "@tanstack/react-router"

import { Button } from "@/components/ui/button"
import {
  activeContextTargetsKey,
  providerDisplayName,
  workspaceDefaultTargetsFromSelection,
} from "@/features/integrations/active-context"

import { useClearActiveContextMutation } from "@/features/integrations/api/clear-active-context"
import { activeContextQueryOptions } from "@/features/integrations/api/get-active-context"
import { contextGroupsQueryOptions } from "@/features/integrations/api/list-context-groups"
import { integrationResourcesQueryOptions } from "@/features/integrations/api/list-integration-resources"
import { integrationProvidersQueryOptions } from "@/features/integrations/api/list-providers"
import { useSetActiveContextMutation } from "@/features/integrations/api/set-active-context"
import {
  useSetMemberDefaultContextMutation,
  useSetWorkspaceDefaultContextMutation,
} from "@/features/integrations/api/set-default-context"
import { ContextSelect } from "@/features/integrations/components/context-select"
import { ProviderMark } from "@/features/integrations/components/provider-mark"
import type {
  ActiveContextSelectionValue,
  DefaultContextRead,
  IntegrationProvider,
  IntegrationResource,
} from "@/features/integrations/types"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"
import { canManageWorkspace } from "@/features/workspaces/permissions"
import { getErrorMessage } from "@/lib/api/errors"
import { cn } from "@/lib/utils"

const listFormatter = new Intl.ListFormat("en", { type: "conjunction" })

export function ConversationContextPicker({ conversationId }: { conversationId: string }) {
  const { workspace } = useActiveWorkspace()
  const activeContextQuery = useQuery(activeContextQueryOptions(conversationId))
  const contextGroupsQuery = useQuery(contextGroupsQueryOptions())
  const resourcesQuery = useQuery(integrationResourcesQueryOptions())
  const setMutation = useSetActiveContextMutation()
  const clearMutation = useClearActiveContextMutation()
  const [error, setError] = useState<string | null>(null)
  const pending = setMutation.isPending || clearMutation.isPending
  const queryUnavailable =
    activeContextQuery.isError || contextGroupsQuery.isError || resourcesQuery.isError
  const disabled =
    workspace.current_user_role === null ||
    pending ||
    queryUnavailable ||
    activeContextQuery.isPending ||
    contextGroupsQuery.isPending ||
    resourcesQuery.isPending
  const activeContext = activeContextQuery.data ?? {
    entries: [],
    targets: [],
    unavailable: [],
  }

  async function handleChange(targets: ActiveContextSelectionValue[]) {
    setError(null)
    try {
      if (targets.length === 0) {
        await clearMutation.mutateAsync(conversationId)
      } else {
        await setMutation.mutateAsync({ activeContext: { targets }, conversationId })
      }
    } catch (mutationError) {
      setError(getErrorMessage(mutationError))
    }
  }

  return (
    <div
      className="flex min-w-0 items-center"
      title={
        error ?? (queryUnavailable ? "Integration context is temporarily unavailable" : undefined)
      }
    >
      <ContextSelect
        compact
        contextGroups={contextGroupsQuery.data?.items ?? []}
        disabled={disabled}
        hasUnavailable={activeContext.unavailable.length > 0}
        onChange={(selection) => {
          void handleChange(selection)
        }}
        resources={resourcesQuery.data ?? []}
        showManageIntegrations
        showPersonalBadges={!workspace.is_personal}
        value={activeContext.targets}
      />
      <span aria-live="polite" className="sr-only">
        {error ?? (queryUnavailable ? "Integration context is temporarily unavailable" : "")}
      </span>
    </div>
  )
}

export function NewConversationContextPicker({
  defaultContext,
  disabled = false,
  onChange,
  value,
}: {
  defaultContext: DefaultContextRead | undefined
  disabled?: boolean
  onChange: (targets: ActiveContextSelectionValue[]) => void
  value: ActiveContextSelectionValue[]
}) {
  const { workspace } = useActiveWorkspace()
  const contextGroupsQuery = useQuery(contextGroupsQueryOptions())
  const resourcesQuery = useQuery(integrationResourcesQueryOptions())
  const providersQuery = useQuery(integrationProvidersQueryOptions())
  const queryUnavailable = contextGroupsQuery.isError || resourcesQuery.isError
  const pickerDisabled =
    disabled ||
    workspace.current_user_role === null ||
    queryUnavailable ||
    contextGroupsQuery.isPending ||
    resourcesQuery.isPending
  const missingProviderKeys = defaultContext?.missing_provider_keys ?? []

  return (
    <div
      className="flex min-w-0 items-center"
      title={queryUnavailable ? "Integration context is temporarily unavailable" : undefined}
    >
      <ContextSelect
        compact
        compactTitle="Active context · applies to the first run in this conversation"
        contextGroups={contextGroupsQuery.data?.items ?? []}
        disabled={pickerDisabled}
        footer={
          defaultContext ? (
            <NewConversationDefaultActions
              defaultContext={defaultContext}
              providers={providersQuery.data ?? []}
              resources={resourcesQuery.data ?? []}
              value={value}
            />
          ) : null
        }
        hasUnavailable={missingProviderKeys.length > 0}
        onChange={onChange}
        resources={resourcesQuery.data ?? []}
        showManageIntegrations
        showPersonalBadges={!workspace.is_personal}
        value={value}
      />
      <span aria-live="polite" className="sr-only">
        {queryUnavailable ? "Integration context is temporarily unavailable" : ""}
      </span>
    </div>
  )
}

function NewConversationDefaultActions({
  defaultContext,
  providers,
  resources,
  value,
}: {
  defaultContext: DefaultContextRead
  providers: IntegrationProvider[]
  resources: IntegrationResource[]
  value: ActiveContextSelectionValue[]
}) {
  const { workspace } = useActiveWorkspace()
  const workspaceMutation = useSetWorkspaceDefaultContextMutation()
  const memberMutation = useSetMemberDefaultContextMutation()
  // Tied to the selection it describes, so it clears when the selection changes.
  const [feedback, setFeedback] = useState<{
    isError: boolean
    selectionKey: string
    text: string
  } | null>(null)
  const selectionKey = activeContextTargetsKey(value)
  const workspaceTargets = workspaceDefaultTargetsFromSelection(
    value,
    resources,
    workspace.is_personal
  )
  const sharedProviderNames = workspaceTargets.flatMap((target) =>
    target.type === "personal_provider" ? [providerDisplayName(target.provider_key, providers)] : []
  )
  const pending = workspaceMutation.isPending || memberMutation.isPending
  // Neither default changes what an agent with its own default starts with.
  const canSaveDefault = defaultContext.source !== "agent"
  const showWorkspaceAction =
    canSaveDefault &&
    canManageWorkspace(workspace.current_user_role) &&
    activeContextTargetsKey(workspaceTargets) !== activeContextTargetsKey(defaultContext.targets)
  const showMemberAction =
    canSaveDefault &&
    !workspace.is_personal &&
    workspace.current_user_role !== null &&
    selectionKey !== activeContextTargetsKey(defaultContext.resolved.targets)
  const visibleFeedback = feedback?.selectionKey === selectionKey ? feedback : null

  async function save(action: "workspace" | "member") {
    setFeedback(null)
    try {
      if (action === "workspace") {
        await workspaceMutation.mutateAsync({ targets: workspaceTargets })
      } else {
        await memberMutation.mutateAsync({ targets: value })
      }
      setFeedback({
        isError: false,
        selectionKey,
        text: action === "workspace" ? "Saved as Workspace Default" : "Saved as My Default",
      })
    } catch (mutationError) {
      setFeedback({ isError: true, selectionKey, text: getErrorMessage(mutationError) })
    }
  }

  if (
    defaultContext.missing_provider_keys.length === 0 &&
    !showWorkspaceAction &&
    !showMemberAction &&
    !visibleFeedback
  ) {
    return null
  }

  return (
    <div className="flex flex-col gap-1">
      {defaultContext.missing_provider_keys.map((providerKey) => (
        <Button
          className="w-full justify-start"
          key={providerKey}
          render={<Link params={{ providerKey }} to="/integrations/$providerKey" />}
          size="sm"
          variant="ghost"
        >
          <ProviderMark className="shrink-0" providerKey={providerKey} />
          Connect Your {providerDisplayName(providerKey, providers)}
        </Button>
      ))}
      {showWorkspaceAction || showMemberAction ? (
        <div className="flex flex-wrap items-center gap-1">
          {showWorkspaceAction ? (
            <Button
              disabled={pending}
              onClick={() => {
                void save("workspace")
              }}
              size="xs"
              type="button"
              variant="ghost"
            >
              Set as Workspace Default
            </Button>
          ) : null}
          {showMemberAction ? (
            <Button
              disabled={pending}
              onClick={() => {
                void save("member")
              }}
              size="xs"
              type="button"
              variant="ghost"
            >
              Set as My Default
            </Button>
          ) : null}
        </div>
      ) : null}
      {showWorkspaceAction && !workspace.is_personal && sharedProviderNames.length > 0 ? (
        <p className="text-muted-foreground px-2 text-xs">
          Everyone gets their own {listFormatter.format(sharedProviderNames)}.
        </p>
      ) : null}
      {visibleFeedback ? (
        <p
          className={cn(
            "px-2 text-xs",
            visibleFeedback.isError ? "text-destructive" : "text-muted-foreground"
          )}
        >
          {visibleFeedback.text}
        </p>
      ) : null}
    </div>
  )
}
