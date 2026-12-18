// apps/web/src/features/conversations/hooks/use-conversation-run-state.ts

import { useEffect, useMemo } from "react"

import type { ConversationWorkspaceContextValue } from "@/features/conversations/conversation-workspace-context"
import type {
  AgentRun,
  PendingDelegatedApproval,
  PendingToolApproval,
} from "@/features/conversations/types"
import { formatStreamError } from "@/features/conversations/run-error-copy"

type UseConversationRunStateParams = {
  activeRun: AgentRun | null
  conversationId: string
  runs: Readonly<Record<string, AgentRun>>
  recoveredApprovals: PendingToolApproval[]
  recoveredDelegations: PendingDelegatedApproval[]
  stream: ConversationWorkspaceContextValue["stream"]
  submittingApprovalRunId: string | null
}

export function useConversationRunState({
  activeRun,
  conversationId,
  runs,
  recoveredApprovals,
  recoveredDelegations,
  stream,
  submittingApprovalRunId,
}: UseConversationRunStateParams) {
  const {
    approvals: streamApprovalsById,
    conversationId: streamConversationId,
    error: streamErrorValue,
    isStreaming: streamIsStreaming,
    isConnected: streamIsConnected,
    messages: rawStreamMessages,
    progressReviews: rawStreamProgressReviews,
    reset: resetStream,
    runId: streamRunId,
    toolCalls: streamToolCallsById,
  } = stream
  const activeRunId = activeRun?.id ?? null
  const activeRunStatus = activeRun?.status ?? null
  const streamToolCallCount = useMemo(
    () => Object.keys(streamToolCallsById).length,
    [streamToolCallsById]
  )
  const streamApprovalCount = useMemo(
    () => Object.keys(streamApprovalsById).length,
    [streamApprovalsById]
  )
  const savedRunSettled = !streamIsConnected && transcriptHasSettledRun(runs, streamRunId)
  const shouldRenderStream = shouldRenderConversationStream({
    savedRunSettled,
    activeRun,
    conversationId,
    streamConversationId,
    submittingApprovalRunId,
  })
  const streamMessages = useMemo(
    () => (shouldRenderStream ? rawStreamMessages : []),
    [shouldRenderStream, rawStreamMessages]
  )
  const streamToolCalls = useMemo(
    () => (shouldRenderStream ? Object.values(streamToolCallsById) : []),
    [shouldRenderStream, streamToolCallsById]
  )
  const streamProgressReviews = useMemo(
    () => (shouldRenderStream ? rawStreamProgressReviews : []),
    [shouldRenderStream, rawStreamProgressReviews]
  )
  const streamApprovals = useMemo(
    () => (streamConversationId === conversationId ? Object.values(streamApprovalsById) : []),
    [conversationId, streamApprovalsById, streamConversationId]
  )
  const visibleStreamApprovals = useMemo(
    () => (shouldRenderStream ? streamApprovals : []),
    [shouldRenderStream, streamApprovals]
  )
  const pendingApprovals = useMemo(
    () =>
      getPendingApprovals({
        activeRunId,
        recoveredApprovals,
        streamApprovals,
        streamRunId,
      }),
    [activeRunId, recoveredApprovals, streamApprovals, streamRunId]
  )
  const pendingDelegations = useMemo(
    () =>
      getPendingDelegations({
        activeRunId,
        recoveredDelegations,
        streamApprovals,
        streamRunId,
      }),
    [activeRunId, recoveredDelegations, streamApprovals, streamRunId]
  )

  // Reconcile shared stream state after server persistence or an approval transition settles it.
  useEffect(() => {
    if (streamConversationId !== conversationId || streamIsConnected) {
      return
    }

    const streamMatchesPendingApproval =
      activeRunStatus === "awaiting_approval" &&
      activeRunId !== null &&
      submittingApprovalRunId !== activeRunId &&
      streamRunId === activeRunId &&
      recoveredApprovals.length > 0

    if (!streamMatchesPendingApproval && !savedRunSettled) {
      return
    }

    if (
      streamIsStreaming ||
      rawStreamMessages.length > 0 ||
      rawStreamProgressReviews.length > 0 ||
      streamToolCallCount > 0 ||
      streamApprovalCount > 0
    ) {
      resetStream()
    }
  }, [
    activeRunId,
    activeRunStatus,
    conversationId,
    savedRunSettled,
    streamApprovalCount,
    streamConversationId,
    streamIsStreaming,
    streamIsConnected,
    streamRunId,
    streamToolCallCount,
    rawStreamMessages.length,
    rawStreamProgressReviews.length,
    recoveredApprovals.length,
    resetStream,
    submittingApprovalRunId,
  ])

  return {
    pendingApprovals,
    pendingDelegations,
    shouldRenderStream,
    streamError:
      shouldRenderStream && streamConversationId === conversationId && streamErrorValue
        ? formatStreamError(streamErrorValue)
        : null,
    streamMessages,
    streamProgressReviews,
    streamToolCalls,
    visibleStreamApprovals,
  }
}

function getPendingApprovals({
  activeRunId,
  recoveredApprovals,
  streamApprovals,
  streamRunId,
}: {
  activeRunId: string | null
  recoveredApprovals: PendingToolApproval[]
  streamApprovals: PendingToolApproval[]
  streamRunId: string | null
}) {
  if (recoveredApprovals.length > 0) {
    return recoveredApprovals
  }

  if (activeRunId !== null && streamRunId === activeRunId) {
    return streamApprovals
  }

  return []
}

function getPendingDelegations({
  activeRunId,
  recoveredDelegations,
  streamApprovals,
  streamRunId,
}: {
  activeRunId: string | null
  recoveredDelegations: PendingDelegatedApproval[]
  streamApprovals: PendingToolApproval[]
  streamRunId: string | null
}) {
  if (recoveredDelegations.length > 0) {
    return recoveredDelegations
  }

  if (activeRunId === null || streamRunId !== activeRunId) {
    return []
  }

  return streamApprovals.map((approval) => approval.delegation).filter(isPendingDelegatedApproval)
}

function isPendingDelegatedApproval(
  delegation: PendingDelegatedApproval | null | undefined
): delegation is PendingDelegatedApproval {
  return delegation !== null && delegation !== undefined
}

// Messages are saved while a run works, and its status can load when they don't. Only a page
// read after the run ended proves that saved messages can replace the visible stream.
export function transcriptHasSettledRun(
  runs: Readonly<Record<string, AgentRun>>,
  streamRunId: string | null
) {
  const status = streamRunId === null ? undefined : runs[streamRunId]?.status
  return status === "completed" || status === "failed" || status === "cancelled"
}

export function shouldRenderConversationStream({
  activeRun,
  savedRunSettled,
  conversationId,
  streamConversationId,
  submittingApprovalRunId,
}: {
  activeRun: { id: string; status: string } | null
  savedRunSettled: boolean
  conversationId: string
  streamConversationId: string | null
  submittingApprovalRunId: string | null
}) {
  if (savedRunSettled || streamConversationId !== conversationId) {
    return false
  }

  return activeRun?.status !== "awaiting_approval" || submittingApprovalRunId === activeRun.id
}
