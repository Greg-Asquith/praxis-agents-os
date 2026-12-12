// apps/web/src/features/conversations/api/list-pinned-conversations.ts

import { queryOptions, useSuspenseQuery } from "@tanstack/react-query"

import { conversationsQueryKeys } from "@/features/conversations/api/list-conversations"
import type { ConversationDetail, ConversationsListResponse } from "@/features/conversations/types"
import { apiRequest } from "@/lib/api/client"

async function listPinnedConversations(signal: AbortSignal) {
  const chats: ConversationDetail[] = []
  let total: number
  do {
    const page = await apiRequest<ConversationsListResponse<ConversationDetail>>(
      "/conversations/",
      {
        signal,
        query: { scope: "pinned", limit: 100, offset: chats.length },
      }
    )
    if (!page.conversations.length) break
    chats.push(...page.conversations)
    total = page.total
  } while (chats.length < total)
  return chats
}

function indexPins(chats: ConversationDetail[]) {
  return new Map(chats.map((chat) => [chat.id, chat]))
}

export function pinnedConversationsQueryOptions() {
  return queryOptions({
    queryKey: [...conversationsQueryKeys.lists(), "pinned"] as const,
    queryFn: ({ signal }) => listPinnedConversations(signal),
    select: indexPins,
    refetchOnWindowFocus: true,
    staleTime: 0,
  })
}

export function usePinnedConversations() {
  // The app shell keeps this list fresh, so opening a menu doesn't fetch it again.
  return useSuspenseQuery({ ...pinnedConversationsQueryOptions(), refetchOnMount: false }).data
}
