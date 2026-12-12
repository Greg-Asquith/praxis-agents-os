// apps/web/src/features/conversations/api/update-archive.ts

import { useMutation, useQueryClient } from "@tanstack/react-query"

import { conversationsQueryKeys } from "@/features/conversations/api/list-conversations"
import { apiRequestNoContent } from "@/lib/api/client"

export function useUpdateArchive(conversationId: string) {
  const client = useQueryClient()
  const detail = conversationsQueryKeys.detail(conversationId)
  const lists = conversationsQueryKeys.lists()

  return useMutation({
    mutationFn: (archived: boolean) =>
      apiRequestNoContent(`/conversations/${conversationId}/archive`, {
        method: "PUT",
        body: { archived },
      }),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: lists }),
        client.invalidateQueries({ queryKey: detail }),
      ])
    },
  })
}
