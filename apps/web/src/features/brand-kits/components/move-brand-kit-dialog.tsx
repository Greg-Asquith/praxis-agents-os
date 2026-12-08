// apps/web/src/features/brand-kits/components/move-brand-kit-dialog.tsx

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"

import { FormAlerts } from "@/components/forms/form-alerts"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { useMoveBrandKitMutation } from "@/features/brand-kits/api/move-brand-kit"
import type { BrandKit } from "@/features/brand-kits/types"
import { workspacesQueryOptions } from "@/features/workspaces/api/list-workspaces"
import { canManageWorkspace } from "@/features/workspaces/permissions"
import { getErrorMessage } from "@/lib/api/errors"

export function MoveBrandKitDialog({
  currentWorkspaceId,
  kit,
  onOpenChange,
}: {
  currentWorkspaceId: string
  kit: BrandKit
  onOpenChange: (open: boolean) => void
}) {
  const workspacesQuery = useQuery(workspacesQueryOptions())
  const mutation = useMoveBrandKitMutation()
  const [targetId, setTargetId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const targets = (workspacesQuery.data?.workspaces ?? []).filter(
    (workspace) =>
      workspace.id !== currentWorkspaceId && canManageWorkspace(workspace.current_user_role)
  )

  async function move() {
    if (!targetId) return
    setError(null)
    try {
      await mutation.mutateAsync({ kitId: kit.id, workspaceId: targetId })
      onOpenChange(false)
    } catch (moveError) {
      setError(getErrorMessage(moveError))
    }
  }

  return (
    <Dialog onOpenChange={onOpenChange} open>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Move to Workspace</DialogTitle>
          <DialogDescription>
            Move {kit.name} to another workspace. Its logos and brand guide are copied there, and
            the originals stay in Files here. Conversations here stop using this kit.
          </DialogDescription>
        </DialogHeader>
        <FormAlerts error={error} errorTitle="Brand Kit not moved" validationEntries={[]} />
        <Field>
          <FieldLabel htmlFor="brand-kit-move-target">Workspace</FieldLabel>
          <Select onValueChange={setTargetId} value={targetId}>
            <SelectTrigger className="w-full" id="brand-kit-move-target">
              <SelectValue placeholder="Choose a workspace" />
            </SelectTrigger>
            <SelectContent align="start">
              {targets.map((workspace) => (
                <SelectItem key={workspace.id} label={workspace.name} value={workspace.id}>
                  {workspace.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <FieldDescription>
            {workspacesQuery.isError
              ? "Your workspaces couldn't be loaded. Close this and try again."
              : targets.length === 0 && !workspacesQuery.isPending
                ? "You need to be an owner or admin of another workspace to move a kit there."
                : "Lists the workspaces where you're an owner or admin."}
          </FieldDescription>
        </Field>
        <DialogFooter>
          <Button
            disabled={mutation.isPending}
            onClick={() => {
              onOpenChange(false)
            }}
            type="button"
            variant="outline"
          >
            Cancel
          </Button>
          <Button
            disabled={!targetId || mutation.isPending}
            onClick={() => {
              void move()
            }}
            type="button"
          >
            {mutation.isPending ? "Moving" : "Move Brand Kit"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
