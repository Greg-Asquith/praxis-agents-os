// apps/web/src/features/integrations/components/replacement-copies.tsx

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Checkbox } from "@/components/ui/checkbox"
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import type { ReplacementCopies } from "@/features/integrations/components/use-replacement-copies"
import type { ConnectionCopy } from "@/features/integrations/types"

export function ReplacementCopiesField({
  disabled,
  state,
}: {
  disabled: boolean
  state: ReplacementCopies
}) {
  const { copies, notUpdated } = state
  if (notUpdated.length > 0) {
    return (
      <Alert>
        <AlertTitle>Not Updated Everywhere</AlertTitle>
        <AlertDescription>
          The new key is saved here, but not in {workspaceNames(notUpdated)}. Replace it in{" "}
          {notUpdated.length === 1 ? "that workspace" : "those workspaces"} directly.
        </AlertDescription>
      </Alert>
    )
  }
  if (copies.length === 0) {
    return null
  }
  return (
    <Field orientation="horizontal">
      <Checkbox
        checked={state.updateCopies}
        className="mt-0.5"
        disabled={disabled}
        id="replacement-update-copies"
        onCheckedChange={state.setUpdateCopies}
      />
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <FieldLabel htmlFor="replacement-update-copies">
          Also Update {copies.length} Other {copies.length === 1 ? "Workspace" : "Workspaces"}
        </FieldLabel>
        <FieldDescription>{workspaceNames(copies)}</FieldDescription>
      </div>
    </Field>
  )
}

function workspaceNames(copies: ConnectionCopy[]) {
  return copies.map((copy) => copy.workspace_name).join(", ")
}
