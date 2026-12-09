// apps/web/src/features/workspaces/components/create-workspace-dialog.tsx

import { useState, type SyntheticEvent } from "react"
import { PlusIcon } from "lucide-react"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { useCreateWorkspaceMutation } from "@/features/workspaces/api/create-workspace"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"
import { getErrorMessage } from "@/lib/api/errors"
import { formString } from "@/lib/forms"

const NO_SOURCE = "none"

export function CreateWorkspaceDialog() {
  const { setWorkspaceBySlug, workspaces } = useActiveWorkspace()
  const createWorkspaceMutation = useCreateWorkspaceMutation()
  const [open, setOpen] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [sourceId, setSourceId] = useState(NO_SOURCE)
  const [notCopied, setNotCopied] = useState<string[]>([])
  const managedWorkspaces = workspaces.filter(
    (workspace) =>
      workspace.current_user_role === "owner" || workspace.current_user_role === "admin"
  )

  function handleOpenChange(nextOpen: boolean) {
    setOpen(nextOpen)
    if (!nextOpen) {
      setError(null)
      setSourceId(NO_SOURCE)
      setNotCopied([])
    }
  }

  function handleSubmit(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)

    const formData = new FormData(event.currentTarget)

    createWorkspaceMutation.mutate(
      {
        name: formString(formData, "name"),
        copy_connections_from_workspace_id: sourceId === NO_SOURCE ? null : sourceId,
      },
      {
        onSuccess: (workspace) => {
          setWorkspaceBySlug(workspace.slug)
          if (workspace.connections_not_copied.length > 0) {
            setNotCopied(workspace.connections_not_copied)
            return
          }
          handleOpenChange(false)
        },
        onError: (mutationError) => {
          setError(getErrorMessage(mutationError))
        },
      }
    )
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogTrigger render={<Button />}>
        <PlusIcon data-icon="inline-start" />
        New Workspace
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>New workspace</DialogTitle>
          <DialogDescription>
            Create a shared workspace for a team, client, or environment.
          </DialogDescription>
        </DialogHeader>
        {notCopied.length > 0 ? (
          <Alert variant="destructive">
            <AlertTitle>Some Connections Not Copied</AlertTitle>
            <AlertDescription>
              The workspace is ready, but {notCopied.join(", ")} didn&apos;t come across. Add them
              from Integrations.
            </AlertDescription>
          </Alert>
        ) : (
          <form id="create-workspace-form" onSubmit={handleSubmit}>
            <FieldGroup>
              {error && (
                <Alert variant="destructive">
                  <AlertTitle>Workspace not created</AlertTitle>
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}
              <Field>
                <FieldLabel htmlFor="workspace-name">Name</FieldLabel>
                <Input id="workspace-name" name="name" required />
              </Field>
              {managedWorkspaces.length > 0 ? (
                <Field>
                  <FieldLabel>Use Connections From</FieldLabel>
                  <Select
                    value={sourceId}
                    onValueChange={(value) => {
                      if (value) setSourceId(value)
                    }}
                  >
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value={NO_SOURCE}>No Workspace</SelectItem>
                      {managedWorkspaces.map((workspace) => (
                        <SelectItem key={workspace.id} value={workspace.id}>
                          {workspace.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <FieldDescription>
                    Copies the connections set up there with a pasted key. Nothing is switched on
                    until you choose what this workspace can use.
                  </FieldDescription>
                </Field>
              ) : null}
            </FieldGroup>
          </form>
        )}
        <DialogFooter>
          {notCopied.length > 0 ? (
            <Button
              type="button"
              onClick={() => {
                handleOpenChange(false)
              }}
            >
              Done
            </Button>
          ) : (
            <>
              <Button
                variant="outline"
                type="button"
                onClick={() => {
                  handleOpenChange(false)
                }}
              >
                Cancel
              </Button>
              <Button
                disabled={createWorkspaceMutation.isPending}
                form="create-workspace-form"
                type="submit"
              >
                {createWorkspaceMutation.isPending ? "Creating" : "Create"}
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
