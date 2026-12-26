// apps/web/src/features/home/api/reset-home-widgets.ts

import { useMutation, useQueryClient } from "@tanstack/react-query"

import {
  homeWidgetQueryKeys,
  homeWidgetsMutationScope,
  storeHomeWidgets,
} from "@/features/home/api/list-home-widgets"
import type { HomeWidgetsResponse } from "@/features/home/types"
import { apiRequest } from "@/lib/api/client"

// Returns this person's Home to the workspace default.
export function useResetHomeWidgetsMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    scope: homeWidgetsMutationScope,
    mutationFn: async () => {
      const queryKey = homeWidgetQueryKeys.list()
      const response = await apiRequest<HomeWidgetsResponse>("/home/widgets/mine", {
        method: "DELETE",
      })
      await storeHomeWidgets(queryClient, queryKey, response)
    },
  })
}
