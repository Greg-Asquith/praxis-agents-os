// apps/web/src/features/agents/components/agent-default-context-section.tsx

import { useState } from "react"
import { ChevronDownIcon } from "lucide-react"

import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { DefaultContextSelect } from "@/features/integrations/components/context-select"
import { SelectedContextList } from "@/features/integrations/components/selected-context-list"
import { useContextPickerOptions } from "@/features/integrations/components/use-context-picker-options"
import type { DefaultContextTarget } from "@/features/integrations/types"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"
import { getErrorMessage } from "@/lib/api/errors"

const FIELD_ID = "agent-default-context"

export function AgentDefaultContextSection({
  collapsible,
  onChange,
  targets,
}: {
  collapsible: boolean
  onChange: (targets: DefaultContextTarget[]) => void
  targets: DefaultContextTarget[]
}) {
  const [open, setOpen] = useState(targets.length > 0)

  if (!collapsible) {
    return (
      <section className="bg-card rounded-md border p-5 sm:p-6">
        <AgentDefaultContextField onChange={onChange} targets={targets} />
      </section>
    )
  }
  return (
    <details
      className="group bg-card rounded-md border"
      onToggle={(event) => {
        setOpen(event.currentTarget.open)
      }}
      open={open}
    >
      <summary className="focus-visible:ring-ring flex cursor-pointer list-none items-center justify-between gap-3 rounded-md px-5 py-4 text-sm outline-none focus-visible:ring-2 focus-visible:ring-offset-2 sm:px-6 [&::-webkit-details-marker]:hidden">
        <span>
          <span className="font-medium">Default Context</span>
          <span className="text-muted-foreground ml-2">
            Optional accounts that conversations with this agent start with
          </span>
        </span>
        <ChevronDownIcon
          aria-hidden="true"
          className="text-muted-foreground size-4 shrink-0 transition-transform group-open:rotate-180"
        />
      </summary>
      <div className="border-t p-5 sm:p-6">
        <AgentDefaultContextField onChange={onChange} targets={targets} />
      </div>
    </details>
  )
}

function AgentDefaultContextField({
  onChange,
  targets,
}: {
  onChange: (targets: DefaultContextTarget[]) => void
  targets: DefaultContextTarget[]
}) {
  const { workspace } = useActiveWorkspace()
  const { error, options } = useContextPickerOptions()

  return (
    <Field>
      <FieldLabel htmlFor={FIELD_ID}>Default Context</FieldLabel>
      <div className="sm:w-80">
        <DefaultContextSelect
          contextGroups={options?.contextGroups ?? []}
          disabled={!options}
          emptyLabel={workspace.is_personal ? "Uses your default" : "Uses each person's default"}
          id={FIELD_ID}
          onChange={onChange}
          personalProviders={options?.personalProviders}
          resources={options?.resources ?? []}
          value={targets}
        />
      </div>
      {options && targets.length > 0 ? (
        <SelectedContextList onChange={onChange} options={options} targets={targets} />
      ) : null}
      <FieldDescription>
        New conversations and schedules with this agent start with these selected, instead of{" "}
        {workspace.is_personal ? "your usual default" : "each person's usual default"}. Anyone can
        change them for a single conversation.
        {workspace.is_personal
          ? null
          : " Under Personal Accounts, choose a service such as Gmail and each person gets their own connected account."}
      </FieldDescription>
      {error ? (
        <FieldDescription className="text-destructive">{getErrorMessage(error)}</FieldDescription>
      ) : null}
    </Field>
  )
}
