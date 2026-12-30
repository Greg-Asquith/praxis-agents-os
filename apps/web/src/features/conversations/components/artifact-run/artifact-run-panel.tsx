// apps/web/src/features/conversations/components/artifact-run/artifact-run-panel.tsx

import { ToolApprovalLoadingCard } from "@/components/tool-ui/approval-card"
import { ToolConversationContext } from "@/components/tool-ui/tool-conversation-context"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { ApprovalDecisionContext } from "@/features/conversations/approval-decision-context"
import type { useArtifactRun } from "@/features/conversations/components/artifact-run/use-artifact-run"
import { ToolCallRow } from "@/features/conversations/components/tool-rows/tool-call-row"
import { approvalActivityIdentity } from "@/lib/tool-activity-identity"

// The tool's own approval card for an Artifact run, as a conversation shows it.
export function ArtifactRunPanel({ run }: { run: ReturnType<typeof useArtifactRun> }) {
  if (run.loadFailed && run.activities.length === 0) {
    return (
      <Alert variant="destructive">
        <AlertTitle>This Didn't Load</AlertTitle>
        <AlertDescription className="grid justify-items-start gap-2">
          Nothing has been changed.
          <Button onClick={run.reload} size="sm" type="button" variant="outline">
            Try Again
          </Button>
        </AlertDescription>
      </Alert>
    )
  }
  return (
    <ToolConversationContext value={run.conversationId}>
      <ApprovalDecisionContext value={run.resolveApprovalControls}>
        <div className="flex min-w-0 flex-col gap-3">
          {run.unavailableReason ? (
            <Alert variant="destructive">
              <AlertTitle>Approval Unavailable</AlertTitle>
              <AlertDescription>{run.unavailableReason}</AlertDescription>
            </Alert>
          ) : null}
          {run.activities.map((activity) => (
            <ToolCallRow activity={activity} defaultOpen key={approvalActivityIdentity(activity)} />
          ))}
          {run.activities.length === 0 ? <ToolApprovalLoadingCard /> : null}
        </div>
      </ApprovalDecisionContext>
    </ToolConversationContext>
  )
}
