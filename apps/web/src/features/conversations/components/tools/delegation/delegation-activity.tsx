// apps/web/src/features/conversations/components/tools/delegation/delegation-activity.tsx

import { Fragment, use, useMemo } from "react"
import { useQuery } from "@tanstack/react-query"

import { ToolConversationContext } from "@/components/tool-ui/tool-conversation-context"
import { conversationMessagesQueryOptions } from "@/features/conversations/api/list-messages"
import { ToolCallRowRendererContext } from "@/features/conversations/components/tool-rows/tool-call-row-renderer"
import { ProgressReviewRow } from "@/features/conversations/components/messages/progress-review-row"
import { delegateActivityItems } from "@/features/conversations/delegation-activity"
import { toolActivityIdentity } from "@/features/conversations/message-parts"

const LIVE_REFRESH_MS = 3_000

// The parent stream never carries the child run's tool calls or progress checks, so the
// card reads them from the delegate's own conversation and refreshes while it is working.
export function DelegationActivity({
  conversationId,
  live,
}: {
  conversationId: string
  live: boolean
}) {
  const renderToolCallRow = use(ToolCallRowRendererContext)
  const { data } = useQuery({
    ...conversationMessagesQueryOptions(conversationId),
    // A failed read has already retried, so it stops here instead of repeating every refresh.
    refetchInterval: (query) => (live && query.state.error === null ? LIVE_REFRESH_MS : false),
  })
  const items = useMemo(
    () => (data ? delegateActivityItems(data.messages, live, data.runs) : []),
    [data, live]
  )

  if (!renderToolCallRow || items.length === 0) {
    return null
  }

  return (
    <ToolConversationContext value={conversationId}>
      <div className="flex min-w-0 flex-col gap-1.5">
        {items.map((item) =>
          item.kind === "progress_review" ? (
            <ProgressReviewRow key={item.review.id} review={item.review} />
          ) : (
            <Fragment key={toolActivityIdentity(item.activity.agentRunId, item.activity.id)}>
              {renderToolCallRow({ activity: item.activity, compact: true, live })}
            </Fragment>
          )
        )}
      </div>
    </ToolConversationContext>
  )
}
