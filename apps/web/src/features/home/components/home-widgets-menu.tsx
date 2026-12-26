// apps/web/src/features/home/components/home-widgets-menu.tsx

import { useState } from "react"
import { EllipsisIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { ConfirmDialog } from "@/components/ui/confirm-dialog"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { useResetHomeWidgetsMutation } from "@/features/home/api/reset-home-widgets"
import { useSetDefaultHomeWidgetsMutation } from "@/features/home/api/set-default-home-widgets"
import { useHomeWidgets } from "@/features/home/use-home-widgets"
import { getErrorMessage } from "@/lib/api/errors"

// What a person can do with their whole layout. Someone on the workspace default has nothing to
// share or go back to, so they see no menu.
export function HomeWidgetsMenu({ canSetDefault }: { canSetDefault: boolean }) {
  const { followsDefault, hasDefault, items } = useHomeWidgets()
  const setDefaultMutation = useSetDefaultHomeWidgetsMutation()
  const resetMutation = useResetHomeWidgetsMutation()
  const [confirming, setConfirming] = useState<"default" | "reset" | null>(null)
  const isEmpty = items?.length === 0
  // With no widgets, saving a default can only clear one that is there.
  const offersDefault = canSetDefault && (!isEmpty || hasDefault)
  if (!items || followsDefault || (!offersDefault && !hasDefault)) {
    return null
  }

  function open(next: "default" | "reset") {
    setDefaultMutation.reset()
    resetMutation.reset()
    setConfirming(next)
  }
  function close() {
    setConfirming(null)
  }

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger
          render={<Button aria-label="Options for your widgets" size="icon-sm" variant="ghost" />}
        >
          <EllipsisIcon />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-60">
          {offersDefault ? (
            <DropdownMenuItem
              onClick={() => {
                open("default")
              }}
            >
              Set As Everyone&apos;s Default
            </DropdownMenuItem>
          ) : null}
          {hasDefault ? (
            <DropdownMenuItem
              onClick={() => {
                open("reset")
              }}
            >
              Reset To Workspace Default
            </DropdownMenuItem>
          ) : null}
        </DropdownMenuContent>
      </DropdownMenu>
      <ConfirmDialog
        confirmLabel="Set As Default"
        confirmPendingLabel="Saving…"
        description={
          <>
            {isEmpty
              ? "Your Home has no widgets, so this removes the default. People who haven't arranged their own Home will see none."
              : "People who haven't arranged their own Home will see these widgets, in this order. A widget that reads an account uses each person's own access."}
            <MutationError error={setDefaultMutation.error} />
          </>
        }
        isPending={setDefaultMutation.isPending}
        onConfirm={() => {
          setDefaultMutation.mutate(undefined, { onSuccess: close })
        }}
        onOpenChange={close}
        open={confirming === "default"}
        title="Set As Everyone's Default?"
        variant="default"
      />
      <ConfirmDialog
        confirmLabel="Reset"
        confirmPendingLabel="Resetting…"
        description={
          <>
            Your own widgets, sizes, and order are replaced by the ones chosen for this workspace.
            The widgets you added stay under Artifacts.
            <MutationError error={resetMutation.error} />
          </>
        }
        isPending={resetMutation.isPending}
        onConfirm={() => {
          resetMutation.mutate(undefined, { onSuccess: close })
        }}
        onOpenChange={close}
        open={confirming === "reset"}
        title="Reset To Workspace Default?"
      />
    </>
  )
}

function MutationError({ error }: { error: Error | null }) {
  return error ? (
    <span className="text-destructive mt-2 block" role="alert">
      {getErrorMessage(error)}
    </span>
  ) : null
}
