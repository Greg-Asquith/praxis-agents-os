// apps/web/src/features/integrations/components/default-context-settings.tsx

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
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
import { activeContextTargetsKey } from "@/features/integrations/active-context"
import { defaultContextQueryOptions } from "@/features/integrations/api/get-default-context"
import {
  useSetMemberDefaultContextMutation,
  useSetWorkspaceDefaultContextMutation,
} from "@/features/integrations/api/set-default-context"
import {
  ContextSelect,
  DefaultContextSelect,
} from "@/features/integrations/components/context-select"
import { SelectedContextList } from "@/features/integrations/components/selected-context-list"
import {
  useContextPickerOptions,
  type ContextPickerOptions,
} from "@/features/integrations/components/use-context-picker-options"
import type {
  ActiveContextSelectionValue,
  DefaultContextRead,
  DefaultContextTarget,
} from "@/features/integrations/types"
import { useUpdateWorkspaceMutation } from "@/features/workspaces/api/update-workspace"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"
import { canManageWorkspace } from "@/features/workspaces/permissions"
import { getErrorMessage } from "@/lib/api/errors"

export function DefaultContextSettings() {
  const { workspace } = useActiveWorkspace()
  const defaultContextQuery = useQuery(defaultContextQueryOptions())
  const { error: optionsError, options } = useContextPickerOptions()
  const queryError = defaultContextQuery.error ?? optionsError
  const defaultContext = defaultContextQuery.data

  return (
    <Card className="border-0! border-none! bg-transparent shadow-none ring-0">
      <CardHeader>
        <CardTitle>Default Context</CardTitle>
        <CardDescription>
          New conversations start with these selected, unless the agent has its own default. Anyone
          can change them for a single conversation.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-7">
        {queryError ? (
          <Alert variant="destructive">
            <AlertTitle>Default context unavailable</AlertTitle>
            <AlertDescription>{getErrorMessage(queryError)}</AlertDescription>
          </Alert>
        ) : defaultContext && options ? (
          <FieldGroup>
            <WorkspaceDefaultField defaultContext={defaultContext} options={options} />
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
}: {
  defaultContext: DefaultContextRead
  options: ContextPickerOptions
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
            personalProviders={options.personalProviders}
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
  options: ContextPickerOptions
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
