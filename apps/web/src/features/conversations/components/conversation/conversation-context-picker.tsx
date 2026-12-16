// apps/web/src/features/conversations/components/conversation/conversation-context-picker.tsx

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { Link } from "@tanstack/react-router"

import { Button } from "@/components/ui/button"
import { useUpdateAgentMutation } from "@/features/agents/api/update-agent"
import type { Agent } from "@/features/agents/types"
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
import { canEditWorkspace, canManageWorkspace } from "@/features/workspaces/permissions"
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
  agent,
  defaultContext,
  disabled = false,
  onChange,
  value,
}: {
  agent: Agent | undefined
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
              agent={agent}
              defaultContext={defaultContext}
              // Feedback about one agent's default doesn't carry over to the next.
              key={agent?.id}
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

const SAVED_FEEDBACK = {
  agent: "Saved as Agent Default",
  member: "Saved as My Default",
  workspace: "Saved as Workspace Default",
}

function NewConversationDefaultActions({
  agent,
  defaultContext,
  providers,
  resources,
  value,
}: {
  agent: Agent | undefined
  defaultContext: DefaultContextRead
  providers: IntegrationProvider[]
  resources: IntegrationResource[]
  value: ActiveContextSelectionValue[]
}) {
  const { workspace } = useActiveWorkspace()
  const workspaceMutation = useSetWorkspaceDefaultContextMutation()
  const memberMutation = useSetMemberDefaultContextMutation()
  const agentMutation = useUpdateAgentMutation()
  // Tied to the selection it describes, so it clears when the selection changes.
  const [feedback, setFeedback] = useState<{
    isError: boolean
    selectionKey: string
    text: string
  } | null>(null)
  const selectionKey = activeContextTargetsKey(value)
  // Agent and workspace defaults follow the same rules for whose accounts they can name.
  const sharedTargets = workspaceDefaultTargetsFromSelection(
    value,
    resources,
    workspace.is_personal
  )
  const sharedProviderNames = sharedTargets.flatMap((target) =>
    target.type === "personal_provider" ? [providerDisplayName(target.provider_key, providers)] : []
  )
  const pending = workspaceMutation.isPending || memberMutation.isPending || agentMutation.isPending
  const selectionChanged = selectionKey !== activeContextTargetsKey(defaultContext.resolved.targets)
  const differsFromSaved =
    activeContextTargetsKey(sharedTargets) !== activeContextTargetsKey(defaultContext.targets)
  const canEditAgent = agent?.is_builtin
    ? canManageWorkspace(workspace.current_user_role)
    : canEditWorkspace(workspace.current_user_role)
  // Saving no targets would clear the agent's default, so the agent's form handles that.
  const showAgentAction =
    agent !== undefined &&
    canEditAgent &&
    value.length > 0 &&
    selectionChanged &&
    (defaultContext.source !== "agent" || differsFromSaved)
  // Neither default changes what an agent with its own default starts with.
  const canSaveDefault = defaultContext.source !== "agent"
  const showWorkspaceAction =
    canSaveDefault && canManageWorkspace(workspace.current_user_role) && differsFromSaved
  const showMemberAction =
    canSaveDefault &&
    !workspace.is_personal &&
    workspace.current_user_role !== null &&
    selectionChanged
  const visibleFeedback = feedback?.selectionKey === selectionKey ? feedback : null

  async function save(action: keyof typeof SAVED_FEEDBACK) {
    setFeedback(null)
    try {
      if (action === "workspace") {
        await workspaceMutation.mutateAsync({ targets: sharedTargets })
      } else if (action === "member") {
        await memberMutation.mutateAsync({ targets: value })
      } else if (agent) {
        await agentMutation.mutateAsync({
          agentId: agent.id,
          payload: { default_active_context: { targets: sharedTargets } },
        })
      }
      setFeedback({ isError: false, selectionKey, text: SAVED_FEEDBACK[action] })
    } catch (mutationError) {
      setFeedback({ isError: true, selectionKey, text: getErrorMessage(mutationError) })
    }
  }

  if (
    defaultContext.missing_provider_keys.length === 0 &&
    !showWorkspaceAction &&
    !showMemberAction &&
    !showAgentAction &&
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
      {showWorkspaceAction || showMemberAction || showAgentAction ? (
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
          {showAgentAction ? (
            <Button
              disabled={pending}
              onClick={() => {
                void save("agent")
              }}
              size="xs"
              type="button"
              variant="ghost"
            >
              Set as Agent Default
            </Button>
          ) : null}
        </div>
      ) : null}
      {(showWorkspaceAction || showAgentAction) &&
      !workspace.is_personal &&
      sharedProviderNames.length > 0 ? (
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
