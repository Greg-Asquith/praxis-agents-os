// apps/web/src/features/conversations/delegation-activity.ts

import {
  parseConversationMessages,
  type ToolActivity,
} from "@/features/conversations/message-parts"
import type { ProgressReview } from "@/features/conversations/message-parts/types"
import { supersededWriteTodoActivityIds } from "@/features/conversations/native-tools/todo-tools"
import type { AgentRun, ConversationMessage } from "@/features/conversations/types"
import { optionalString } from "@/lib/guards"

export type DelegateActivityItem =
  { kind: "tool"; activity: ToolActivity } | { kind: "progress_review"; review: ProgressReview }

// Tool calls and progress checks a delegate made in its own conversation, in order, ready to
// render in the parent's card. While the delegation is live, calls without a result count as
// running rather than unknown.
export function delegateActivityItems(
  messages: ConversationMessage[],
  live = false,
  runs: Readonly<Record<string, AgentRun>> = {}
): DelegateActivityItem[] {
  const childRunId = live ? latestRunId(messages) : null
  const parsed = parseConversationMessages(
    messages,
    childRunId && !runs[childRunId]
      ? { id: childRunId, status: "running" }
      : (runs[childRunId ?? ""] ?? null),
    [],
    undefined,
    null,
    [],
    [],
    runs
  )
  const superseded = supersededWriteTodoActivityIds(
    parsed.flatMap((message) => message.toolActivities)
  )

  // Approvals the delegate is waiting on already appear in the parent conversation.
  return parsed.flatMap((message): DelegateActivityItem[] => [
    ...(message.parts ?? []).flatMap((part): DelegateActivityItem[] =>
      part.kind === "progress_review" ? [{ kind: "progress_review", review: part.review }] : []
    ),
    ...message.toolActivities
      .filter(
        (activity) =>
          activity.kind === "call" &&
          activity.status !== "awaiting_approval" &&
          !superseded.has(activity.id)
      )
      .map((activity) => ({ kind: "tool" as const, activity })),
  ])
}

function latestRunId(messages: ConversationMessage[]): string | null {
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const runId = optionalString(messages[index]?.metadata?.["agent_run_id"])
    if (runId) {
      return runId
    }
  }
  return null
}
