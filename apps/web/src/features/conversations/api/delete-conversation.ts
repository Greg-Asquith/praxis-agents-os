// apps/web/src/features/conversations/api/delete-conversation.ts

import { useMutation, useQueryClient } from "@tanstack/react-query"
import { useRouter } from "@tanstack/react-router"

import { conversationsQueryKeys } from "@/features/conversations/api/list-conversations"
import { apiRequestNoContent } from "@/lib/api/client"

export function useDeleteConversation(conversationId: string) {
  const client = useQueryClient()
  const router = useRouter()
  const lists = conversationsQueryKeys.lists()
  const detail = conversationsQueryKeys.detail(conversationId)
  const messages = conversationsQueryKeys.messages(conversationId)
  const activeRun = conversationsQueryKeys.activeRun(conversationId)

  return useMutation({
    mutationFn: () => apiRequestNoContent(`/conversations/${conversationId}`, { method: "DELETE" }),
    onSuccess: async () => {
      await client.cancelQueries({ queryKey: detail })
      client.setQueryData(detail, null)
      client.removeQueries({ queryKey: messages })
      client.removeQueries({ queryKey: activeRun })
      if (router.state.location.pathname === `/conversations/${conversationId}`) {
        await router.navigate({ to: "/conversations", replace: true })
      }
    },
    onSettled: () => client.invalidateQueries({ queryKey: lists }),
  })
}
