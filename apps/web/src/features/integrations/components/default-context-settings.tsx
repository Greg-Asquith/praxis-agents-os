// apps/web/src/features/integrations/components/default-context-settings.tsx

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { Layers3Icon, XIcon } from "lucide-react"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Field,
  FieldContent,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
import { Switch } from "@/components/ui/switch"
import {
  activeContextSelectionKey,
  activeContextTargetsKey,
  isSelectableContextResource,
  providerDisplayName,
} from "@/features/integrations/active-context"
import { defaultContextQueryOptions } from "@/features/integrations/api/get-default-context"
import { contextGroupsQueryOptions } from "@/features/integrations/api/list-context-groups"
import { integrationResourcesQueryOptions } from "@/features/integrations/api/list-integration-resources"
import { integrationProvidersQueryOptions } from "@/features/integrations/api/list-providers"
import {
  useSetMemberDefaultContextMutation,
  useSetWorkspaceDefaultContextMutation,
} from "@/features/integrations/api/set-default-context"
import {
  ContextSelect,
  DefaultContextSelect,
} from "@/features/integrations/components/context-select"
import { ProviderMark } from "@/features/integrations/components/provider-mark"
import { formatIntegrationResourceValue } from "@/features/integrations/format"
import type {
  ActiveContextSelectionValue,
  DefaultContextRead,
  DefaultContextTarget,
  IntegrationContextGroup,
  IntegrationProvider,
  IntegrationResource,
} from "@/features/integrations/types"
import { useUpdateWorkspaceMutation } from "@/features/workspaces/api/update-workspace"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"
import { canManageWorkspace } from "@/features/workspaces/permissions"
import { getErrorMessage } from "@/lib/api/errors"
import { cn } from "@/lib/utils"

type PickerOptions = {
  contextGroups: IntegrationContextGroup[]
  providers: IntegrationProvider[]
  resources: IntegrationResource[]
}

export function DefaultContextSettings() {
  const { workspace } = useActiveWorkspace()
  const defaultContextQuery = useQuery(defaultContextQueryOptions())
  const contextGroupsQuery = useQuery(contextGroupsQueryOptions())
  const resourcesQuery = useQuery(integrationResourcesQueryOptions())
  const providersQuery = useQuery(integrationProvidersQueryOptions())
  const queryError =
    defaultContextQuery.error ??
    contextGroupsQuery.error ??
    resourcesQuery.error ??
    providersQuery.error
  const defaultContext = defaultContextQuery.data
  const options: PickerOptions = {
    contextGroups: contextGroupsQuery.data?.items ?? [],
    providers: providersQuery.data ?? [],
    resources: resourcesQuery.data ?? [],
  }
  const ready =
    defaultContext !== undefined &&
    contextGroupsQuery.isSuccess &&
    resourcesQuery.isSuccess &&
    providersQuery.isSuccess

  return (
    <Card className="border-0! border-none! bg-transparent shadow-none ring-0">
      <CardHeader>
        <CardTitle>Default Context</CardTitle>
        <CardDescription>
          New conversations start with these selected. Anyone can change them for a single
          conversation.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-7">
        {queryError ? (
          <Alert variant="destructive">
            <AlertTitle>Default context unavailable</AlertTitle>
            <AlertDescription>{getErrorMessage(queryError)}</AlertDescription>
          </Alert>
        ) : ready ? (
          <FieldGroup>
            <WorkspaceDefaultField
              defaultContext={defaultContext}
              options={options}
              personalProviders={
                workspace.is_personal
                  ? undefined
                  : providersQuery.data.filter(
                      (provider) => provider.owner_scope === "user" && provider.configured
                    )
              }
            />
            {workspace.is_personal ? null : (
              <MemberDefaultField defaultContext={defaultContext} options={options} />
            )}
          </FieldGroup>
        ) : (
          <p className="text-muted-foreground text-sm">Loading default context</p>
        )}
        <AgentSelectionField />
      </CardContent>
    </Card>
  )
}

function WorkspaceDefaultField({
  defaultContext,
  options,
  personalProviders,
}: {
  defaultContext: DefaultContextRead
  options: PickerOptions
  personalProviders: IntegrationProvider[] | undefined
}) {
  const { workspace } = useActiveWorkspace()
  const mutation = useSetWorkspaceDefaultContextMutation()
  const canManage = canManageWorkspace(workspace.current_user_role)
  const saved = defaultContext.targets
  const [draft, setDraft] = useDraft<DefaultContextTarget>(saved)
  const [error, setError] = useState<string | null>(null)
  const isDirty = activeContextTargetsKey(draft) !== activeContextTargetsKey(saved)

  async function handleSave() {
    setError(null)
    try {
      await mutation.mutateAsync({ targets: draft })
    } catch (mutationError) {
      setError(getErrorMessage(mutationError))
    }
  }

  return (
    <Field>
      <FieldLabel htmlFor="settings-workspace-default-context">Workspace Default</FieldLabel>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <div className="sm:w-80">
          <DefaultContextSelect
            contextGroups={options.contextGroups}
            disabled={!canManage || mutation.isPending}
            id="settings-workspace-default-context"
            onChange={setDraft}
            personalProviders={personalProviders}
            resources={options.resources}
            value={draft}
          />
        </div>
        {canManage && isDirty ? (
          <Button
            disabled={mutation.isPending}
            onClick={() => {
              void handleSave()
            }}
            type="button"
          >
            {mutation.isPending ? "Saving" : "Save Default"}
          </Button>
        ) : null}
      </div>
      <SelectedContextList
        onChange={canManage && !mutation.isPending ? setDraft : undefined}
        options={options}
        targets={draft}
      />
      <FieldDescription>
        {workspace.is_personal
          ? "Choose the exact accounts you want."
          : "Under Personal Accounts, choose a service such as Gmail and each person gets their own connected account."}
        {canManage ? null : " Owners and admins change this."}
      </FieldDescription>
      {defaultContext.stale_targets.length > 0 && canManage ? (
        <FieldDescription className="text-warning-text">
          Some saved accounts or groups no longer exist. Remove them, then click Save Default.
        </FieldDescription>
      ) : null}
      {error ? <FieldDescription className="text-destructive">{error}</FieldDescription> : null}
    </Field>
  )
}

function MemberDefaultField({
  defaultContext,
  options,
}: {
  defaultContext: DefaultContextRead
  options: PickerOptions
}) {
  const mutation = useSetMemberDefaultContextMutation()
  const memberTargets = defaultContext.member_targets
  const saved = memberTargets ?? defaultContext.resolved.targets
  const [draft, setDraft] = useDraft<ActiveContextSelectionValue>(saved)
  const [error, setError] = useState<string | null>(null)
  const isDirty = activeContextTargetsKey(draft) !== activeContextTargetsKey(saved)

  async function save(targets: ActiveContextSelectionValue[] | null) {
    setError(null)
    try {
      await mutation.mutateAsync(targets ? { targets } : null)
    } catch (mutationError) {
      setError(getErrorMessage(mutationError))
    }
  }

  return (
    <Field>
      <FieldLabel htmlFor="settings-member-default-context">My Default</FieldLabel>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <div className="sm:w-80">
          <ContextSelect
            contextGroups={options.contextGroups}
            disabled={mutation.isPending}
            id="settings-member-default-context"
            onChange={setDraft}
            resources={options.resources}
            showPersonalBadges
            value={draft}
          />
        </div>
        {isDirty ? (
          <Button
            disabled={mutation.isPending}
            onClick={() => {
              void save(draft)
            }}
            type="button"
          >
            {mutation.isPending ? "Saving" : "Save My Default"}
          </Button>
        ) : null}
        {memberTargets !== null ? (
          <Button
            disabled={mutation.isPending}
            onClick={() => {
              void save(null)
            }}
            type="button"
            variant="outline"
          >
            Use Workspace Default
          </Button>
        ) : null}
      </div>
      <SelectedContextList
        onChange={mutation.isPending ? undefined : setDraft}
        options={options}
        targets={draft}
      />
      <FieldDescription>
        {memberTargets === null
          ? "Same as Workspace. Save your own to replace it for you, including your own accounts."
          : "Replaces the workspace default for you. Later changes to the workspace default don't reach you until you click Use Workspace Default."}
      </FieldDescription>
      {error ? <FieldDescription className="text-destructive">{error}</FieldDescription> : null}
    </Field>
  )
}

function AgentSelectionField() {
  const { workspace } = useActiveWorkspace()
  const mutation = useUpdateWorkspaceMutation()
  const canManage = canManageWorkspace(workspace.current_user_role)
  const disabled = !canManage || mutation.isPending

  return (
    <Field className="sm:max-w-xl" data-disabled={disabled} orientation="horizontal">
      <FieldContent>
        <FieldLabel htmlFor="settings-agent-context-selection">
          Let Agents Select Accounts
        </FieldLabel>
        <FieldDescription id="settings-agent-context-selection-description">
          When nothing is selected for a service, an agent can select one of the accounts you can
          use. It asks when several could fit.
          {canManage ? null : " Owners and admins change this."}
        </FieldDescription>
        {mutation.error ? (
          <FieldDescription className="text-destructive">
            {getErrorMessage(mutation.error)}
          </FieldDescription>
        ) : null}
      </FieldContent>
      <Switch
        aria-describedby="settings-agent-context-selection-description"
        checked={workspace.agent_context_selection_enabled}
        disabled={disabled}
        id="settings-agent-context-selection"
        onCheckedChange={(checked) => {
          mutation.mutate({
            workspaceId: workspace.id,
            payload: { agent_context_selection_enabled: checked },
          })
        }}
      />
    </Field>
  )
}

// Edits start from the saved targets and reset whenever the saved targets change.
function useDraft<T extends DefaultContextTarget>(saved: T[]) {
  const savedKey = activeContextTargetsKey(saved)
  const [draft, setDraft] = useState<{ savedKey: string; targets: T[] } | null>(null)
  const targets = draft?.savedKey === savedKey ? draft.targets : saved
  return [
    targets,
    (next: T[]) => {
      setDraft({ savedKey, targets: next })
    },
  ] as const
}

function SelectedContextList<T extends DefaultContextTarget>({
  onChange,
  options,
  targets,
}: {
  onChange: ((targets: T[]) => void) | undefined
  options: PickerOptions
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

function selectedContextRow(target: DefaultContextTarget, options: PickerOptions) {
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
        ? `Context Group · ${String(count)} ${count === 1 ? "resource" : "resources"}`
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
