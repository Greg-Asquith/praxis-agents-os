// apps/web/src/features/conversations/api/update-pin.ts

import { useMutation, useQueryClient } from "@tanstack/react-query"

import { pinnedConversationsQueryOptions } from "@/features/conversations/api/list-pinned-conversations"
import { apiRequestNoContent } from "@/lib/api/client"

export function useUpdatePin() {
  const client = useQueryClient()
  const { queryKey } = pinnedConversationsQueryOptions()
  return useMutation({
    mutationFn: ({ conversationId, pinned }: { conversationId: string; pinned: boolean }) =>
      apiRequestNoContent(`/conversations/${conversationId}/pin`, {
        method: "PUT",
        body: { pinned },
      }),
    onSettled: () => client.invalidateQueries({ queryKey, exact: true }),
  })
}
