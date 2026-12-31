// apps/web/src/features/conversations/components/artifact-run/use-artifact-run.ts

import { useEffect, useEffectEvent, useMemo, useRef, useState } from "react"
import { useQuery } from "@tanstack/react-query"

import { readArtifactAction } from "@/features/artifacts/api/read-artifact-action"
import { useCancelAgentRunMutation } from "@/features/conversations/api/cancel-run"
import { agentRunApprovalStateQueryOptions } from "@/features/conversations/api/get-approval-state"
import {
  reviewApproval,
  type ApprovalReviewInput,
} from "@/features/conversations/api/review-approval"
import { useInlineApprovals } from "@/features/conversations/hooks/use-inline-approvals"
import { projectConversationTimeline } from "@/features/conversations/message-parts/timeline"
import { approvalConflictMessage } from "@/features/conversations/run-error-copy"
import { useAgentStream } from "@/features/conversations/stream/use-agent-stream"
import type { AgentRunResumeDecision, PendingToolApproval } from "@/features/conversations/types"
import { useToolPresentations } from "@/features/tools/use-tool-presentations"
import { ApiError } from "@/lib/api/errors"
import type { ArtifactActionStatus } from "@/lib/widgets"

const NO_APPROVALS: PendingToolApproval[] = []
const NO_STREAM = {
  approvals: [],
  conversationId: null,
  isStreaming: false,
  messages: [],
  runId: null,
  toolCalls: [],
}

export type ArtifactRunOutcome = {
  status: ArtifactActionStatus
  // True when the approval ran out before the person's decision counted.
  expired?: boolean
}

// Follows one Artifact run from its approval card to the word the Artifact is told. It reads by
// run ID only, because the run's conversation is hidden.
export function useArtifactRun({
  artifactId,
  onOutcome,
  onSent,
  runId,
}: {
  artifactId: string
  // Called once.
  onOutcome: (status: ArtifactActionStatus) => void
  // Called when a decision leaves the app. From then on the run is never cancelled.
  onSent: () => void
  runId: string
}) {
  const [outcome, setOutcome] = useState<ArtifactRunOutcome | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const sentRef = useRef(false)
  const submittingRef = useRef(false)
  const dismissedRef = useRef(false)
  const finishedRef = useRef(false)
  const stream = useAgentStream()
  const cancelRun = useCancelAgentRunMutation()
  const presentationFor = useToolPresentations()
  const approvalStateQuery = useQuery({
    ...agentRunApprovalStateQueryOptions(runId),
    refetchOnReconnect: false,
    refetchOnWindowFocus: false,
  })
  const approvalState = approvalStateQuery.data
  const approvals = approvalState?.approvals ?? NO_APPROVALS
  const revision = approvalState?.approval_revision ?? null
  const conversationId = approvalState?.conversation_id ?? null

  function finish(next: ArtifactRunOutcome) {
    if (finishedRef.current) return
    finishedRef.current = true
    setOutcome(next)
    onOutcome(next.status)
  }

  function cancel(next: ArtifactRunOutcome) {
    if (finishedRef.current) return
    cancelRun.mutate({ runId })
    finish(next)
  }

  async function readStatus() {
    try {
      return (await readArtifactAction({ artifactId, runId })).status
    } catch {
      return null
    }
  }

  const refused =
    approvalStateQuery.error instanceof ApiError &&
    [404, 409].includes(approvalStateQuery.error.status)
  const onRefused = useEffectEvent(() => {
    if (!sentRef.current) cancel({ status: "cancelled", expired: true })
  })
  useEffect(() => {
    if (refused) onRefused()
  }, [refused])

  async function submit(decisions: AgentRunResumeDecision[], submittedRevision?: string) {
    if (!conversationId || !submittedRevision) return
    sentRef.current = true
    submittingRef.current = true
    setIsSubmitting(true)
    onSent()
    try {
      let failure: unknown = null
      try {
        await stream.resumeRun({
          conversationId,
          runId,
          payload: { decisions, approval_revision: submittedRevision },
        })
      } catch (error) {
        if (isExpired(error)) {
          finish({ status: "cancelled", expired: true })
          return
        }
        failure = error
      }
      const status = await readStatus()
      if (status === "no_result" && failure instanceof ApiError && failure.status === 409) {
        // The run ended before the decision arrived, so nothing changed.
        finish({ status: "cancelled", expired: true })
        return
      }
      if (status === "awaiting_approval" && failure && dismissedRef.current) {
        // Nothing left the app, and the dialog has closed, so nobody is left to ask.
        sentRef.current = false
        cancel({ status: "cancelled" })
        return
      }
      if (status === "awaiting_approval" && !dismissedRef.current) {
        // The decision didn't count, or the tool asks a second question.
        const next = await approvalStateQuery.refetch()
        if (failure) {
          // Nothing left the app, so closing the dialog cancels the run.
          sentRef.current = false
          throw new Error(
            approvalConflictMessage(failure) ?? "Your decision didn't send. Try again.",
            { cause: failure }
          )
        }
        if (next.data && next.data.approval_revision !== submittedRevision) return
      }
      finish({ status: statusAfterDecision(status) })
    } finally {
      submittingRef.current = false
      setIsSubmitting(false)
    }
  }

  async function review(input: ApprovalReviewInput) {
    try {
      await reviewApproval(input)
    } catch (error) {
      if (isExpired(error)) {
        cancel({ status: "cancelled", expired: true })
        return
      }
      await approvalStateQuery.refetch()
      const message = approvalConflictMessage(error)
      throw message ? new Error(message, { cause: error }) : error
    }
    await approvalStateQuery.refetch()
  }

  // The person closed the dialog.
  function dismiss() {
    dismissedRef.current = true
    if (finishedRef.current) return
    if (!sentRef.current) {
      cancel({ status: "cancelled" })
    } else if (!submittingRef.current) {
      void readStatus().then((status) => {
        finish({ status: statusAfterDecision(status) })
      })
    }
  }

  const timeline = useMemo(
    () =>
      projectConversationTimeline({
        approvals,
        approvalRevision: revision,
        assistantAgentId: "",
        conversationId: conversationId ?? "",
        messages: [],
        pendingDelegations: [],
        pendingUserMessages: [],
        pendingWorkflow: null,
        stream: NO_STREAM,
        transcriptRun: { id: runId, status: "awaiting_approval" },
      }),
    [approvals, conversationId, revision, runId]
  )
  const inlineApprovals = useInlineApprovals({
    activeRunId: runId,
    approvalRevision: revision,
    approvals,
    enabled: approvals.length > 0,
    isSubmitting,
    onReview: review,
    onSubmit: submit,
    presentationFor,
  })

  return {
    activities: timeline.orphanApprovals,
    conversationId,
    dismiss,
    loadFailed: approvalStateQuery.isError && !refused,
    outcome,
    reload: () => {
      void approvalStateQuery.refetch()
    },
    resolveApprovalControls: inlineApprovals.resolveApprovalControls,
    unavailableReason: inlineApprovals.unavailableReason,
  }
}

// Once a decision has left the app, only the server's own word counts.
function statusAfterDecision(status: string | null): ArtifactActionStatus {
  if (status === "done" || status === "failed") return status
  return status === "declined" ? "cancelled" : "unknown"
}

function isExpired(error: unknown) {
  return error instanceof ApiError && error.problem?.["code"] === "approval_expired"
}
