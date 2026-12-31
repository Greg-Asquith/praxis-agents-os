// apps/web/src/features/conversations/components/artifact-run/artifact-action-dialog.tsx

import { useEffect, useEffectEvent, useState } from "react"
import { CircleAlertIcon, CircleCheckIcon, CircleSlashIcon } from "lucide-react"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import { ArtifactRunPanel } from "@/features/conversations/components/artifact-run/artifact-run-panel"
import {
  useArtifactRun,
  type ArtifactRunOutcome,
} from "@/features/conversations/components/artifact-run/use-artifact-run"
import type { ArtifactAction, ArtifactActionStatus } from "@/lib/widgets"

export function ArtifactActionDialog({
  action,
  artifactId,
  onDone,
  onOutcome,
  onSent,
  runId,
}: {
  action: ArtifactAction
  artifactId: string
  // The dialog is closed and the outcome is known, so another change can start.
  onDone: () => void
  onOutcome: (status: ArtifactActionStatus) => void
  onSent: () => void
  runId: string
}) {
  const [open, setOpen] = useState(true)
  // Kept mounted while closed, so an approved change is still followed to its end.
  const run = useArtifactRun({ artifactId, onOutcome, onSent, runId })
  const done = !open && run.outcome !== null
  const reportDone = useEffectEvent(onDone)
  useEffect(() => {
    if (done) reportDone()
  }, [done])

  return (
    <Dialog
      // A stray click beside the dialog must not throw away a change and its edits.
      disablePointerDismissal
      onOpenChange={(nextOpen) => {
        if (nextOpen) return
        setOpen(false)
        run.dismiss()
      }}
      open={open}
    >
      {/* Focus stays out of the frame, which would otherwise keep counting clicks as its own. */}
      <DialogContent
        className="max-h-[calc(100dvh-2rem)] grid-cols-[minmax(0,1fr)] content-start overflow-y-auto sm:max-w-3xl"
        finalFocus={false}
      >
        <DialogHeader className="pr-8">
          <DialogTitle className="leading-snug wrap-break-word">{action.label}</DialogTitle>
          <DialogDescription className="wrap-break-word">
            This Artifact {run.outcome ? "asked" : "wants"} to make a change
            {action.account_label ? ` in ${action.account_label}` : null}.
            {run.outcome ? null : " Nothing happens unless you approve it."}
          </DialogDescription>
        </DialogHeader>
        {run.outcome ? (
          <>
            <ArtifactRunResult outcome={run.outcome} />
            <DialogFooter>
              <DialogClose render={<Button variant="outline" />}>Close</DialogClose>
            </DialogFooter>
          </>
        ) : (
          <ArtifactRunPanel run={run} />
        )}
      </DialogContent>
    </Dialog>
  )
}

function ArtifactRunResult({ outcome }: { outcome: ArtifactRunOutcome }) {
  if (outcome.status === "done" || (outcome.status === "cancelled" && !outcome.expired)) {
    const Icon = outcome.status === "done" ? CircleCheckIcon : CircleSlashIcon
    return (
      <p className="flex items-center gap-2" role="status">
        <Icon
          aria-hidden="true"
          className={outcome.status === "done" ? "text-success size-4" : "size-4"}
        />
        {outcome.status === "done"
          ? "The change was made."
          : "You declined this. Nothing was changed."}
      </p>
    )
  }
  const [title, text] = outcome.expired
    ? ["This Request Ran Out of Time", "Nothing was changed. Close this and try again."]
    : outcome.status === "unknown"
      ? ["Check Before Trying Again", "The change may or may not have been made."]
      : ["The Change Wasn't Made", "It didn't go through. You can close this and try again."]
  return (
    <Alert>
      <CircleAlertIcon />
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>{text}</AlertDescription>
    </Alert>
  )
}
